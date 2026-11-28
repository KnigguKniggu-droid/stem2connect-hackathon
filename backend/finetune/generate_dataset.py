"""Validate extractor annotations and split them by source document."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from ..fetcher import link
from ..model_client import SYSTEM
from .excerpt_targets import find_reference_id, live_prompt, validate_passages

SETUP_FIELDS = ("hardware", "precision", "dataset_or_workload", "model", "metric", "context_length")
STANCES = {"SUPPORTS", "REFUTES", "LIMITATION", "CONTEXT"}
INSTRUCTION = (
    "For the given hypothesis extract the paper's actual experimental setup and verifiable text evidence. "
    "Return JSON with setup {hardware,precision,dataset_or_workload,model,metric,context_length} "
    "and passages [{quote,locator,stance}]. Use empty strings for unknown setup fields. "
    "Select up to 3 exact contiguous quotes, each at most 25 words. Copy their locator exactly. "
    "Stance is SUPPORTS, REFUTES, LIMITATION, or CONTEXT, based on the quoted claim for its own conditions. "
    "Supply quotes from experimental methods, results, or limitations, without stitching words together."
)


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    return " ".join(text.split())


def valid_quote(quote: object, source: str) -> bool:
    if not isinstance(quote, str):
        return False
    quote = normalized(quote)
    return len(quote) >= 26 and len(quote.split()) <= 25 and quote in normalized(source)


def clean_answer(answer: object, pages: list[dict], max_passages: int = 3) -> dict:
    if not isinstance(answer, dict) or set(answer) != {"setup", "passages"}:
        raise ValueError("Answer must contain exactly setup and passages")
    setup = answer["setup"]
    if not isinstance(setup, dict) or set(setup) - set(SETUP_FIELDS):
        raise ValueError("Answer setup includes an unsupported field")
    if any(not isinstance(value, str) or len(value) > 320 for value in setup.values()):
        raise ValueError("Setup values must be at most 320 characters")
    passages = answer["passages"]
    if not isinstance(passages, list) or len(passages) > max_passages:
        raise ValueError(f"Answer passages must be a list of at most {max_passages} items")
    locators = {page["locator"]: page["text"] for page in pages}
    clean = []
    for item in passages:
        if not isinstance(item, dict) or set(item) != {"locator", "stance", "quote"}:
            raise ValueError("Evidence must contain exactly locator, stance and quote")
        locator, stance, quote = item["locator"], item["stance"], item["quote"]
        if not isinstance(stance, str) or stance not in STANCES:
            raise ValueError("Unsupported evidence stance")
        if not isinstance(locator, str) or locator not in locators or not valid_quote(quote, locators[locator]):
            raise ValueError("Evidence is not an exact contiguous quote at its claimed locator")
        clean.append({"quote": normalized(quote), "locator": locator, "stance": stance})
    combined = "\n".join(locators.values())
    unsupported_setup = [key for key, value in setup.items() if value and normalized(value) not in normalized(combined)]
    if unsupported_setup:
        raise ValueError(f"Setup value lacks a literal source span for: {', '.join(unsupported_setup)}")
    return {"setup": {field: setup.get(field, "") for field in SETUP_FIELDS}, "passages": clean}


def prepare(record: dict, target_format: str = "quote") -> dict:
    if target_format not in {"quote", "excerpt-id"}:
        raise ValueError("Unknown extractor target format")
    group_id, title, hypothesis = (record.get(key) for key in ("group_id", "title", "hypothesis"))
    if any(not isinstance(item, str) or not item.strip() for item in (group_id, title, hypothesis)):
        raise ValueError("group_id, title and hypothesis are required")
    origin = record.get("origin")
    if origin not in {"synthetic_fixture", "curated_source"}:
        raise ValueError("origin must be synthetic_fixture or curated_source")
    source_url, source_license = record.get("source_url", ""), record.get("source_license", "")
    if origin == "curated_source":
        if not link(source_url) or not isinstance(source_license, str) or not source_license.strip():
            raise ValueError("A curated source requires an HTTPS URL and its source license or permission")
        source_url = urlsplit(source_url)._replace(query="", fragment="").geturl()
    elif source_url:
        raise ValueError("Synthetic fixtures must not cite real papers")
    else:
        source_url = ""

    raw_pages = record.get("pages")
    if not isinstance(raw_pages, list) or not 1 <= len(raw_pages) <= 6:
        raise ValueError("Supply 1–6 source pages or sections per example")
    pages = []
    for value in raw_pages:
        if not isinstance(value, dict) or any(
            not isinstance(value.get(key), str) or not value[key].strip()
            for key in ("locator", "text")
        ):
            raise ValueError("Every page requires non-empty locator and text")
        if len(value["locator"]) > 180 or len(value["text"]) > 2700:
            raise ValueError("Locators may contain up to 180 characters, source excerpts up to 2700")
        pages.append({"locator": value["locator"].strip(), "text": normalized(value["text"])})
    if len({page["locator"] for page in pages}) != len(pages):
        raise ValueError("Each example must have unique locators")

    annotation = record.get("answer")
    if target_format == "quote":
        prompt = {"instruction": INSTRUCTION, "hypothesis": hypothesis, "title": title, "pages": pages}
        answer = clean_answer(annotation, pages)
    else:
        if not isinstance(annotation, dict) or set(annotation) != {"setup", "passages"}:
            raise ValueError("Answer must contain exactly setup and passages")
        raw_passages = annotation["passages"]
        if not isinstance(raw_passages, list) or any(not isinstance(item, dict) for item in raw_passages):
            raise ValueError("Answer must contain a list of evidence annotations")
        quotes = [{key: item.get(key) for key in ("locator", "stance", "quote")} for item in raw_passages]
        source_answer = clean_answer({"setup": annotation["setup"], "passages": quotes}, pages, max_passages=4)
        prompt = live_prompt(title, hypothesis, pages)
        selected = []
        for evidence, item in zip(source_answer["passages"], raw_passages, strict=True):
            excerpt_id = find_reference_id(evidence["quote"], evidence["locator"], prompt)
            kind, summary = item.get("kind"), item.get("summary")
            if origin == "synthetic_fixture":
                kind = kind or ("LIMITATION" if evidence["stance"] == "LIMITATION" else "SETUP")
                summary = summary or evidence["quote"]
            selected.append({"excerpt_id": excerpt_id, "stance": evidence["stance"], "kind": kind, "summary": summary})
        answer = {"setup": source_answer["setup"], "passages": selected}
        answer["passages"] = validate_passages(answer, prompt)
    group_id = normalized(group_id).casefold()
    return {
        "group_id": group_id, "origin": origin, "source_url": source_url, "target_format": target_format,
        "source_key": source_url.casefold().rstrip("/"), "source_license": source_license,
        "page_hashes": [hashlib.sha256(page["text"].encode()).hexdigest() for page in pages],
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False, separators=(",", ":"))},
        ],
    }


def split_records(
    records: list[dict], validation_fraction: float, seed: int, *,
    target_format: str = "quote", holdout: list[dict] | None = None,
) -> tuple[list[dict], list[dict]]:
    if not 0 < validation_fraction < 1:
        raise ValueError("Validation fraction must be between zero and one")
    groups, validation = defaultdict(list), defaultdict(list)
    seen = {}

    def add_examples(rows: list[dict], destination: dict) -> None:
        for record in rows:
            prepared = prepare(record, target_format)
            group = prepared["group_id"]
            fingerprints = [f"page:{digest}" for digest in prepared["page_hashes"]]
            if prepared["source_key"]:
                fingerprints.append(f"source:{prepared['source_key']}")
            for fingerprint in fingerprints:
                if seen.setdefault(fingerprint, group) != group:
                    raise ValueError("The same source page or URL appears in two document groups")
            destination[group].append(prepared)

    add_examples(records, groups)
    if holdout is not None:
        add_examples(holdout, validation)
        if not groups or not validation or groups.keys() & validation.keys():
            raise ValueError("Explicit train and holdout must be nonempty and use disjoint document groups")
        return (
            [row for group in sorted(groups) for row in groups[group]],
            [row for group in sorted(validation) for row in validation[group]],
        )
    if len(groups) < 2:
        raise ValueError("At least two distinct document groups are required")
    candidate_groups = sorted(groups)
    random.Random(seed).shuffle(candidate_groups)
    validation_count = min(len(groups) - 1, max(1, round(len(groups) * validation_fraction)))
    validation_groups = set(candidate_groups[:validation_count])
    train = [row for group in candidate_groups if group not in validation_groups for row in groups[group]]
    validation = [row for group in candidate_groups if group in validation_groups for row in groups[group]]
    return train, validation


def fixtures(target_format: str = "quote") -> list[dict]:
    """Handwritten fictional method summaries. They are never paper evidence."""
    descriptions = [
        ("Wind output", "Seasonal data", "Every model was scored on a separate chronological test month.",
         "The wind-speed station was missing readings during the largest storms."),
        ("Token quantization", "FP16", "The reference run stored attention keys and values in FP16.",
         "The speed result excludes feature extraction and data loading overhead."),
        ("Soil moisture", "Canopy sensor", "The experiment compared a canopy sensor with a ground sensor.",
         "Rainfall estimates were unavailable for two of the three test sites."),
        ("Image classification", "Balanced accuracy", "The evaluation reported balanced accuracy for the six held-out classes.",
         "Both splits include images photographed against the same fixed background."),
        ("Load shifting", "Fan electricity", "The recorded outcome was fan electricity during the evening peak.",
         "The room temperature sensor was reset before the second session."),
        ("Text search", "Retrieval queries", "The model ranked retrieval queries against a collection of public sample documents.",
         "The benchmark contains no examples with ambiguous or incomplete queries."),
        ("Rainfall simulation", "Three catchments", "Three catchments were evaluated using a single synthetic rain event.",
         "The simulations do not include clogged drains or antecedent soil moisture."),
        ("Battery degradation", "Two cells", "The laboratory measured capacity in two cells at constant temperature.",
         "The observation window was too short to measure seasonal capacity loss."),
    ]
    records = []
    for index, (topic, setup, method, caveat) in enumerate(descriptions):
        distractor = (
            f" The {topic.lower()} benchmark reused the same evaluation procedure in its repeated session."
            if target_format == "excerpt-id" else ""
        )
        pages = [
            {"locator": "Fixture methods", "text": f"Test setup: {setup}. {method}"},
            {"locator": "Fixture limitations", "text": caveat + distractor},
        ]
        prompts = [
            (f"What treatment or evaluation was used in this fictional {topic.lower()} experiment?",
             "Fixture methods", method, "CONTEXT"),
            (f"Can this fictional {topic.lower()} result be confidently generalized?",
             "Fixture limitations", caveat, "LIMITATION"),
        ]
        records.extend({
            "group_id": f"fixture-{index}-{topic.lower().replace(' ', '-')}",
            "origin": "synthetic_fixture", "title": f"Synthetic fixture: {topic}",
            "hypothesis": question, "pages": pages,
            "answer": {
                "setup": {"precision": "FP16"} if target_format == "excerpt-id" and setup == "FP16" else {},
                "passages": [{"locator": locator, "stance": stance, "quote": quote}],
            },
        } for question, locator, quote, stance in prompts)
    return records


def read_jsonl(path: Path) -> list[dict]:
    result = []
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError("expected an object")
        except ValueError as error:
            raise ValueError(f"{path.name} line {number}: {error}") from error
        result.append(record)
    return result


def write_jsonl(path: Path, records: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for item in records:
            stream.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Annotated and permission-cleared input JSONL")
    source.add_argument("--fixtures", action="store_true", help="Use a tiny, fictional software smoke corpus")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--target-format", choices=("excerpt-id", "quote"), default="excerpt-id")
    cli.add_argument("--holdout-input", type=Path, help="Use this separately annotated document set for evaluation")
    cli.add_argument("--validation-fraction", type=float, default=0.25)
    cli.add_argument("--seed", type=int, default=42)
    args = cli.parse_args()
    train, validation = split_records(
        fixtures(args.target_format) if args.fixtures else read_jsonl(args.input), args.validation_fraction, args.seed,
        target_format=args.target_format, holdout=read_jsonl(args.holdout_input) if args.holdout_input else None,
    )
    args.output.mkdir(parents=True, exist_ok=False)
    stats = {
        "seed": args.seed, "validation_fraction": None if args.holdout_input else args.validation_fraction,
        "target_format": args.target_format, "explicit_holdout": bool(args.holdout_input), "splits": {},
    }
    for name, rows in (("train", train), ("validation", validation)):
        file = args.output / f"{name}.jsonl"
        write_jsonl(file, rows)
        stats["splits"][name] = {
            "examples": len(rows), "group_ids": sorted({row["group_id"] for row in rows}),
            "origins": sorted({row["origin"] for row in rows}),
            "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
        }
    (args.output / "dataset_manifest.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
