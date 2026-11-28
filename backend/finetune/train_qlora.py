"""Supervise a 4-bit NF4 base model with citation-checked extractor annotations."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import random
import time
from pathlib import Path

from ..model_client import _object
from .excerpt_targets import validate_passages
from .generate_dataset import clean_answer, read_jsonl, valid_quote

BASE_MODEL = "Qwen/Qwen2.5-7B-Instruct"


def load_dataset(directory: Path) -> dict:
    manifest = json.loads((directory / "dataset_manifest.json").read_text(encoding="utf-8"))
    result = {}
    for split in ("train", "validation"):
        path = directory / f"{split}.jsonl"
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["splits"][split]["sha256"]:
            raise ValueError(f"{split} file does not match the verified dataset manifest")
        rows = read_jsonl(path)
        if not rows or len(rows) != manifest["splits"][split]["examples"]:
            raise ValueError(f"{split} has an unexpected number of rows")
        for row in rows:
            messages = row["messages"]
            if [message["role"] for message in messages] != ["system", "user", "assistant"]:
                raise ValueError("Expected one system, user, and assistant message per example")
            answer, prompt = json.loads(messages[-1]["content"]), json.loads(messages[1]["content"])
            if row.get("target_format") == "excerpt-id":
                validate_passages(answer, prompt)
            elif row.get("target_format", "quote") == "quote":
                clean_answer(answer, prompt["pages"])
            else:
                raise ValueError("Unknown extractor target format")
        result[split] = rows
    train_groups = {row["group_id"] for row in result["train"]}
    validation_groups = {row["group_id"] for row in result["validation"]}
    if train_groups & validation_groups:
        raise ValueError("Train and validation share a source document group")
    formats = {row.get("target_format", "quote") for rows in result.values() for row in rows}
    if len(formats) != 1:
        raise ValueError("Train and validation must use the same output format")
    return result


def encode(row: dict, tokenizer, torch, device, max_length: int) -> dict:
    messages = row["messages"]
    prefix = tokenizer.apply_chat_template(messages[:-1], tokenize=False, add_generation_prompt=True)
    prefix_ids = tokenizer.encode(prefix, add_special_tokens=False)
    target_ids = tokenizer.encode(messages[-1]["content"], add_special_tokens=False)
    if tokenizer.eos_token_id is not None:
        target_ids.append(tokenizer.eos_token_id)
    if len(prefix_ids) + len(target_ids) > max_length:
        raise ValueError(f"{row['group_id']} exceeds --max-length; shorten source excerpts or raise the limit")
    return {
        "input_ids": torch.tensor([prefix_ids + target_ids], device=device),
        "attention_mask": torch.ones((1, len(prefix_ids) + len(target_ids)), device=device, dtype=torch.long),
        "labels": torch.tensor([[-100] * len(prefix_ids) + target_ids], device=device),
        "prompt_length": len(prefix_ids),
    }


def measure(model, tokenizer, torch, rows: list[dict], batches: list[dict], max_new_tokens: int) -> dict:
    model.eval()
    weighted_loss = 0.0
    scored_tokens = 0
    generated, valid_json, proposed, verified, matched, expected = 0, 0, 0, 0, 0, 0
    exact_ids, rank_one_hits, valid_with_evidence = 0, 0, 0
    per_example = []
    with torch.inference_mode():
        for row, batch in zip(rows, batches, strict=True):
            tensor_inputs = {key: batch[key] for key in ("input_ids", "attention_mask", "labels")}
            outputs = model(**tensor_inputs)
            target_tokens = int((batch["labels"] != -100).sum())
            weighted_loss += float(outputs.loss) * target_tokens
            scored_tokens += target_tokens
            if not max_new_tokens:
                continue
            location = batch["prompt_length"]
            tokens = model.generate(
                input_ids=batch["input_ids"][:, :location],
                attention_mask=batch["attention_mask"][:, :location],
                do_sample=False, max_new_tokens=max_new_tokens,
                pad_token_id=tokenizer.pad_token_id,
            )
            generated += 1
            text = tokenizer.decode(tokens[0, location:], skip_special_tokens=True).strip()
            prompt = json.loads(row["messages"][1]["content"])
            pages = prompt["pages"]
            raw_expected = json.loads(row["messages"][-1]["content"])["passages"]
            expected += len(raw_expected)
            if row.get("target_format") == "excerpt-id":
                expected_ids = {item["excerpt_id"] for item in raw_expected}
                rank_one_hits += int(bool(prompt["excerpts"]) and prompt["excerpts"][0]["excerpt_id"] in expected_ids)
                detail = {
                    "group_id": row["group_id"], "annotated_ids": sorted(expected_ids),
                    "valid": False, "selected_ids": [],
                }
                per_example.append(detail)
                try:
                    prediction = _object(text)
                    selected = validate_passages(prediction, prompt)
                except ValueError:
                    continue
                valid_json += 1
                valid_with_evidence += bool(selected)
                proposed += len(selected)
                verified += len(selected)
                predicted_ids = {item["excerpt_id"] for item in selected}
                exact_ids += len(predicted_ids & expected_ids)
                predicted_labels = {(item["excerpt_id"], item["stance"], item["kind"]) for item in selected}
                matched += sum((item["excerpt_id"], item["stance"], item["kind"]) in predicted_labels
                               for item in raw_expected)
                detail["valid"] = True
                detail["selected_ids"] = sorted(predicted_ids)
                continue
            try:
                prediction = _object(text)
            except ValueError:
                continue
            passages = prediction.get("passages") if isinstance(prediction, dict) else None
            if isinstance(passages, list):
                locators = {page["locator"]: page["text"] for page in pages}
                for passage in passages:
                    proposed += 1
                    locator = passage.get("locator") if isinstance(passage, dict) else None
                    if isinstance(locator, str) and locator in locators and valid_quote(passage.get("quote"), locators[locator]):
                        verified += 1
            try:
                clean = clean_answer(prediction, pages)
            except ValueError:
                continue
            valid_json += 1
            valid_with_evidence += bool(clean["passages"])
            matched += sum(item in clean["passages"] for item in raw_expected)
    loss = weighted_loss / scored_tokens
    if not math.isfinite(loss):
        raise ValueError("Validation loss was not finite")
    metrics = {
        "examples": len(rows),
        "assistant_token_loss": loss, "assistant_tokens": scored_tokens,
        "generations": generated, "schema_and_citations_valid": valid_json,
        "generated_quotes": proposed, "verified_generated_quotes": verified,
        "exact_annotated_passages_found": matched, "annotated_passages": expected,
        "valid_generations_with_evidence": valid_with_evidence,
    }
    if rows and rows[0].get("target_format") == "excerpt-id":
        metrics.update({
            "selected_reference_ids": exact_ids, "rank_one_reference_hits": rank_one_hits,
            "annotated_id_stance_kind_matches": matched, "per_example": per_example,
        })
    return metrics


def train(args) -> dict:
    import bitsandbytes as bnb
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    rows = load_dataset(args.dataset)
    if args.output.exists():
        raise ValueError("--output already exists. Pick a new directory to preserve the previous run.")
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    device = args.device
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable in this PyTorch build. Use a CUDA-enabled environment or --device cpu.")
    if device == "cpu" and args.cpu_threads:
        torch.set_num_threads(args.cpu_threads)
    compute_dtype = torch.float32 if device == "cpu" else (
        torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    )
    map_location = "cuda:0" if device == "cuda" else "cpu"
    load_options = {"revision": args.revision, "local_files_only": args.offline, "trust_remote_code": False}
    tokenizer = AutoTokenizer.from_pretrained(args.model, **load_options)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        args.model, device_map={"": map_location}, dtype=compute_dtype,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=compute_dtype,
            bnb_4bit_use_double_quant=True,
        ),
        **load_options,
    )
    commit = getattr(model.config, "_commit_hash", None) or args.revision
    quantized_layers = sum(isinstance(module, bnb.nn.Linear4bit) for module in model.modules())
    if quantized_layers == 0:
        raise RuntimeError("The base model did not load any 4-bit layers")
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=device == "cuda")
    model = get_peft_model(model, LoraConfig(
        r=16, lora_alpha=16, target_modules="all-linear", lora_dropout=0.0, task_type="CAUSAL_LM",
    ))
    adapter = {name: value for name, value in model.named_parameters() if value.requires_grad}
    if not adapter or any("lora_" not in name for name in adapter):
        raise RuntimeError("Expected only LoRA parameters to be trainable")
    initial = {name: value.detach().cpu().clone() for name, value in adapter.items()}
    optimizer = torch.optim.AdamW(adapter.values(), lr=args.learning_rate)
    train_batches = [encode(row, tokenizer, torch, map_location, args.max_length) for row in rows["train"]]
    test_rows = rows["validation"][:args.evaluation_examples]
    test_batches = [encode(row, tokenizer, torch, map_location, args.max_length) for row in test_rows]
    started = time.monotonic()
    with model.disable_adapter():
        baseline = measure(model, tokenizer, torch, test_rows, test_batches, args.max_new_tokens)
    updates = 0
    observed_losses = []
    for epoch in range(args.epochs):
        model.train()
        ordered = list(train_batches)
        random.Random(args.seed + epoch).shuffle(ordered)
        for start in range(0, len(ordered), args.gradient_accumulation):
            optimizer.zero_grad(set_to_none=True)
            micro_batches = ordered[start:start + args.gradient_accumulation]
            for batch in micro_batches:
                outputs = model(**{key: batch[key] for key in ("input_ids", "attention_mask", "labels")})
                if not torch.isfinite(outputs.loss):
                    raise RuntimeError("Training loss was not finite")
                observed_losses.append(float(outputs.loss.detach()))
                (outputs.loss / len(micro_batches)).backward()
            if not any(value.grad is not None and bool(torch.any(value.grad)) for value in adapter.values()):
                raise RuntimeError("No nonzero LoRA gradient reached the adapter")
            torch.nn.utils.clip_grad_norm_(adapter.values(), 1.0, error_if_nonfinite=True)
            optimizer.step()
            updates += 1
            if args.max_steps and updates >= args.max_steps:
                break
        if args.max_steps and updates >= args.max_steps:
            break

    changed = sum(not torch.equal(initial[name], value.detach().cpu()) for name, value in adapter.items())
    if not changed:
        raise RuntimeError("Optimizer steps did not change any LoRA tensor")
    adapted = measure(model, tokenizer, torch, test_rows, test_batches, args.max_new_tokens)
    report = {
        "base_model": args.model, "base_revision": commit, "device": device, "quantization": "4-bit NF4, nested",
        "compute_dtype": str(compute_dtype), "seed": args.seed, "optimizer_steps": updates,
        "quantized_layers": quantized_layers, "trainable_adapter_parameters": sum(value.numel() for value in adapter.values()),
        "updated_adapter_tensors": changed, "mean_training_token_loss": sum(observed_losses) / len(observed_losses),
        "train_examples_available": len(train_batches), "validation_examples_available": len(rows["validation"]),
        "evaluation_scope": sorted({row["origin"] for row in test_rows}),
        "target_format": test_rows[0].get("target_format", "quote"),
        "evaluation_document_groups": len({row["group_id"] for row in test_rows}),
        "max_new_tokens": args.max_new_tokens, "max_length": args.max_length,
        "baseline": baseline, "adapted": adapted, "seconds_after_loading": time.monotonic() - started,
        "software": {package: importlib.metadata.version(package) for package in
                     ("torch", "transformers", "peft", "bitsandbytes", "accelerate")},
    }
    args.output.mkdir(parents=True, exist_ok=False)
    model.save_pretrained(args.output, safe_serialization=True)
    tokenizer.save_pretrained(args.output)
    if not (args.output / "adapter_model.safetensors").is_file():
        raise RuntimeError("PEFT did not write an adapter_model.safetensors file")
    (args.output / "training_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--model", default=BASE_MODEL)
    cli.add_argument("--revision")
    cli.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    cli.add_argument("--cpu-threads", type=int, default=4)
    cli.add_argument("--epochs", type=int, default=1)
    cli.add_argument("--gradient-accumulation", type=int, default=4)
    cli.add_argument("--max-steps", type=int, default=0, help="0 runs all requested epochs")
    cli.add_argument("--max-length", type=int, default=2048)
    cli.add_argument("--evaluation-examples", type=int, default=4)
    cli.add_argument("--max-new-tokens", type=int, default=192, help="0 evaluates token loss only")
    cli.add_argument("--learning-rate", type=float, default=2e-4)
    cli.add_argument("--seed", type=int, default=42)
    cli.add_argument("--offline", action="store_true", help="Use locally cached base-model files")
    args = cli.parse_args()
    if min(args.epochs, args.gradient_accumulation, args.max_length, args.evaluation_examples) < 1:
        cli.error("Epochs, accumulation, length and evaluation counts must be positive")
    if min(args.cpu_threads, args.max_steps, args.max_new_tokens) < 0 or args.learning_rate <= 0:
        cli.error("Limits must be nonnegative and the learning rate must be positive")
    try:
        report = train(args)
    except (ImportError, OSError, KeyError, ValueError, RuntimeError, NotImplementedError) as error:
        cli.exit(1, f"QLoRA training failed: {type(error).__name__}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
