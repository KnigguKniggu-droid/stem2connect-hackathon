"""Build a small attributed paper holdout from local publisher PDFs."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pymupdf

from ..build_presets import SOURCES
from .generate_dataset import normalized, prepare, write_jsonl

ANNOTATIONS = (
    (
        "ruler", "ruler-v2.pdf",
        "Does one successful retrieval test establish broad long-context reliability?",
        "all models exhibit large performance drops as the context length increases",
        "REFUTES", "NEGATIVE_RESULT", "Evaluated models performed worse at longer context lengths.",
    ),
    (
        "middle", "middle.pdf",
        "Does relevant information position leave long-context performance unchanged?",
        "degrades when models must access relevant information in the middle of long contexts",
        "REFUTES", "NEGATIVE_RESULT", "The tested models struggled when relevant information appeared in the middle.",
    ),
    (
        "kivi", "kivi.pdf",
        "Should the value cache use per-channel grouping under the KIVI design?",
        "the value cache should be quantized per-token",
        "REFUTES", "CLAIM", "The authors recommend token-wise grouping of value-cache elements.",
    ),
)

DIAGNOSTIC_ANNOTATIONS = (
    (
        "longbench-v2", "longbench-v2.pdf",
        "Can the reported accuracy curve below 200k establish a causal effect of longer inputs on the model?",
        "the distribution of tasks differs significantly across each length range",
        "LIMITATION", "LIMITATION", "The length bins have different task mixes, so they cannot isolate length.",
    ),
    (
        "gear", "gear.pdf",
        "Does GEAR address unusually large errors by keeping a stand-alone sparse correction beyond the shared low-rank component?",
        "a sparse matrix S to capture the individual outliers",
        "SUPPORTS", "SETUP", "GEAR uses a separate sparse correction for individual outliers.",
    ),
)
DIAGNOSTIC_WINDOWS = {"longbench-v2": (12, 3), "gear": (0, 2)}


def build_holdout(source_dir: Path, profile: str = "pilot") -> list[dict]:
    rows = []
    annotations = ANNOTATIONS + (DIAGNOSTIC_ANNOTATIONS if profile == "diagnostic" else ())
    for key, filename, hypothesis, phrase, stance, kind, summary in annotations:
        paper_id, title, source_url, *_ = SOURCES[key]
        record = None
        window = DIAGNOSTIC_WINDOWS.get(key)
        with pymupdf.open(source_dir / filename) as document:
            for page in document:
                source = normalized(page.get_text())
                match = re.search(re.escape(phrase), source, flags=re.IGNORECASE)
                if match is None:
                    continue
                locator = f"PDF page {page.number + 1}"
                preceding_words = len(source[:match.start()].split())
                tokens = source.split()
                for left_context in ((window[0],) if window else (12, 8, 4, 0)):
                    start = max(0, preceding_words - left_context)
                    source_excerpt = " ".join(tokens[start:start + 68])
                    record = {
                        "group_id": paper_id, "origin": "curated_source", "title": title,
                        "source_url": source_url, "source_license": "CC BY 4.0",
                        "hypothesis": hypothesis, "pages": [{"locator": locator, "text": source_excerpt}],
                        "answer": {
                            "setup": {},
                            "passages": [{
                                "quote": match.group(), "locator": locator, "stance": stance,
                                "kind": kind, "summary": summary,
                            }],
                        },
                    }
                    try:
                        prepared = prepare(record, "excerpt-id")
                    except ValueError:
                        record = None
                        continue
                    if window:
                        answer = json.loads(prepared["messages"][-1]["content"])
                        if answer["passages"][0]["excerpt_id"] != window[1]:
                            raise ValueError(f"Diagnostic rank changed for {paper_id}")
                    break
                if record:
                    break
        if not record:
            raise ValueError(f"Could not map an exact source quote for {paper_id}")
        rows.append(record)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=("pilot", "diagnostic"), default="pilot")
    args = parser.parse_args()
    rows = build_holdout(args.source_dir, args.profile)
    if args.output.exists():
        parser.error("The holdout output path already exists")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.output, rows)
    print(f"Wrote {len(rows)} verified annotations from {len({row['group_id'] for row in rows})} held-out papers.")


if __name__ == "__main__":
    main()
