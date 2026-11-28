"""Evaluate the local extractor with gold excerpt IDs and report rejection reasons."""

from __future__ import annotations

import argparse
import json
import os
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from ..model_client import _object
from ..pipeline import _ground_passages, _ground_setup
from .excerpt_targets import validate_passages
from .generate_dataset import prepare, read_jsonl


def score_generation(row: dict, text: str, finish: str, preview: bool = False) -> dict:
    prompt = json.loads(row["messages"][1]["content"])
    gold = json.loads(row["messages"][-1]["content"])["passages"]
    gold_ids = {item["excerpt_id"] for item in gold}
    result = {
        "paper": row["group_id"], "expected_ids": sorted(gold_ids),
        "candidate_count": len(prompt["excerpts"]),
        "expected_labels": [{
            "excerpt_id": item["excerpt_id"], "stance": item["stance"], "kind": item["kind"],
        } for item in gold],
        "first_rank_hits": len(gold_ids & {1}), "first_two_rank_hits": len(gold_ids & {1, 2}),
        "finish": finish, "strict_selected_ids": [], "strict_reference_hits": 0,
        "runtime_grounded_ids": [], "runtime_reference_hits": 0, "runtime_labeled_matches": 0,
    }
    if not isinstance(text, str):
        return {**result, "state": "invalid_json", "detail": "Local model returned no text"}
    if preview:
        result["generated_preview"] = text[:1100]
    try:
        prediction = _object(text)
    except ValueError as error:
        reason = error.msg if isinstance(error, json.JSONDecodeError) else str(error)
        return {**result, "state": "invalid_json", "detail": reason}

    document = {
        "paper_id": row["group_id"], "sources": ["Evaluation PDF"], "pages": prompt["pages"],
        "url": row["source_url"], "title": prompt.get("title", ""),
    }
    candidates = {
        (item["quote"], item["locator"]): item["excerpt_id"] for item in prompt["excerpts"]
    }
    evidence, findings = _ground_passages(document, prediction.get("passages"), prompt["excerpts"], prompt.get("hypothesis", ""))
    setup = prediction.get("setup")
    _, setup_sources = _ground_setup(document, setup, prompt["pages"])
    runtime_ids = {candidates[(item.quote, item.locator)] for item in evidence}
    labels = {
        (candidates[(item.evidence.quote, item.evidence.locator)], item.evidence.stance, item.kind)
        for item in findings
    }
    result.update({
        "runtime_grounded_ids": sorted(runtime_ids),
        "runtime_reference_hits": len(runtime_ids & gold_ids),
        "runtime_dropped_setup_fields": sorted(
            field for field, value in setup.items()
            if isinstance(value, str) and value.strip() and field not in setup_sources
        ) if isinstance(setup, dict) else [],
        "runtime_labeled_matches": sum(
            (item["excerpt_id"], item["stance"], item["kind"]) in labels for item in gold
        ),
    })
    if preview:
        result["grounded_finding_summaries"] = [{
            "excerpt_id": candidates[(item.evidence.quote, item.evidence.locator)],
            "kind": item.kind, "stance": item.evidence.stance, "summary": item.summary,
        } for item in findings]
    try:
        strict = validate_passages(prediction, prompt)
    except ValueError as error:
        return {**result, "state": "invalid_payload", "detail": str(error)}
    ids = {item["excerpt_id"] for item in strict}
    return {
        **result, "state": "grounded" if ids else "empty",
        "strict_selected_ids": sorted(ids), "strict_reference_hits": len(ids & gold_ids),
    }


def summary(cases: list[dict]) -> dict:
    totals = Counter(case["state"] for case in cases)
    return {
        "cases": len(cases), "state_counts": dict(totals),
        "offered_candidates": sum(case["candidate_count"] for case in cases),
        "strict_selections": sum(len(case["strict_selected_ids"]) for case in cases),
        "runtime_grounded_selections": sum(len(case["runtime_grounded_ids"]) for case in cases),
        "runtime_dropped_setup_fields": sum(len(case.get("runtime_dropped_setup_fields", [])) for case in cases),
        **{
            key: sum(case.get(key, 0) for case in cases)
            for key in ("first_rank_hits", "first_two_rank_hits", "strict_reference_hits",
                        "runtime_reference_hits", "runtime_labeled_matches")
        },
    }


def evaluate_ollama(args, rows: list[dict]) -> dict:
    endpoint = urlsplit(os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"))
    if (
        endpoint.scheme != "http" or endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}
        or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment
        or endpoint.path not in {"", "/"}
    ):
        raise ValueError("The gate only sends excerpts to a local Ollama server")
    model = args.model or os.getenv("OLLAMA_EXTRACTOR_MODEL", "qwen3:4b-instruct-2507-q4_K_M")
    cases = []
    with httpx.Client(timeout=httpx.Timeout(42, connect=4), trust_env=False) as client:
        for row in rows:
            start = time.monotonic()
            try:
                response = client.post(f"{endpoint.geturl().rstrip('/')}/api/chat", json={
                    "model": model, "messages": row["messages"][:2], "stream": False,
                    "format": "json", "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 1700},
                    "keep_alive": "5m",
                })
                response.raise_for_status()
                payload = response.json()
                scored = score_generation(
                    row, payload["message"]["content"], payload.get("done_reason", ""), args.preview,
                )
            except (httpx.HTTPError, KeyError, ValueError, TypeError) as error:
                scored = score_generation(row, "", "request_error")
                scored["state"] = "transport_error"
                scored["detail"] = type(error).__name__
            scored["seconds"] = round(time.monotonic() - start, 3)
            cases.append(scored)
    return {"model": model, "decode": "Ollama JSON constrained", "summary": summary(cases), "cases": cases}


def diagnose_adapter(args, rows: list[dict]) -> dict:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    run = json.loads((args.adapter / "training_report.json").read_text(encoding="utf-8"))
    if run.get("target_format") != "excerpt-id":
        raise ValueError("This gate compares adapters trained with the excerpt-ID target")
    tokenizer = AutoTokenizer.from_pretrained(args.adapter, local_files_only=True)
    torch.set_num_threads(args.cpu_threads)
    model = AutoModelForCausalLM.from_pretrained(
        run["base_model"], revision=run["base_revision"], local_files_only=True,
        device_map={"": "cpu"}, dtype=torch.float32, trust_remote_code=False,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float32,
            bnb_4bit_use_double_quant=True,
        ),
    )
    model = PeftModel.from_pretrained(model, args.adapter, local_files_only=True).eval()
    model.config.use_cache = False

    def generate() -> list[dict]:
        cases = []
        with torch.inference_mode():
            for row in rows:
                start = time.monotonic()
                prompt = tokenizer.apply_chat_template(row["messages"][:2], tokenize=False, add_generation_prompt=True)
                tokens = tokenizer(prompt, return_tensors="pt", add_special_tokens=False)
                generated = model.generate(
                    **tokens, do_sample=False, max_new_tokens=args.max_new_tokens,
                    pad_token_id=tokenizer.pad_token_id,
                )[0, tokens["input_ids"].shape[1]:]
                finish = "length" if len(generated) == args.max_new_tokens else "stop"
                result = score_generation(
                    row, tokenizer.decode(generated, skip_special_tokens=True), finish, args.preview,
                )
                result["generated_tokens"] = len(generated)
                result["seconds"] = round(time.monotonic() - start, 3)
                cases.append(result)
        return cases

    with model.disable_adapter():
        base = generate()
    adapted = generate()
    return {
        "model": run["base_model"], "revision": run["base_revision"], "decode": "Hugging Face greedy",
        "base": {"summary": summary(base), "cases": base},
        "adapted": {"summary": summary(adapted), "cases": adapted},
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ollama", action="store_true")
    mode.add_argument("--adapter", type=Path)
    cli.add_argument("--input", type=Path, required=True, help="Reviewed excerpt-ID holdout annotations")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--limit", type=int, default=5)
    cli.add_argument("--preview", action="store_true", help="Keep small output previews for local diagnosis")
    cli.add_argument("--model")
    cli.add_argument("--max-new-tokens", type=int, default=132)
    cli.add_argument("--cpu-threads", type=int, default=4)
    args = cli.parse_args()
    if args.output.exists() or min(args.limit, args.max_new_tokens, args.cpu_threads) < 1:
        cli.error("Choose positive limits and a new output path")
    annotations = read_jsonl(args.input)[:args.limit]
    if not annotations or any(row.get("origin") != "curated_source" for row in annotations):
        cli.error("Supply one or more reviewed research-paper annotations")
    rows = [prepare(row, "excerpt-id") for row in annotations]
    report = evaluate_ollama(args, rows) if args.ollama else diagnose_adapter(args, rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "cases"}, indent=2))


if __name__ == "__main__":
    main()
