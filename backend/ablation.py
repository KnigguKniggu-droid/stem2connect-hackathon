"""Experiment-control ablation (William's backend share).

POST /api/benchmark/ablation runs the registered benchmark preview (benchmarks.run_preview) for
the baseline, all selected controls, and each selected control alone. It then reports what each
control adds or changes. Only registered benchmark functions run here. The exported Python stays
a download for the user to run.
"""
from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .benchmarks import run_preview, workload
from .schemas import AnalysisResponse

router = APIRouter()
DENOMINATOR = re.compile(r"\bof (\d+)\b")


class AblationRequest(BaseModel):
    query_id: str = Field(max_length=120)
    risk_ids: list[str] = Field(default_factory=list, max_length=30)


def ordered(analysis: AnalysisResponse, risk_ids: list[str]) -> list[str]:
    """Risk order follows the pre-mortem list, matching the order the workbench applies patches."""
    wanted = set(risk_ids)
    patches = analysis.starter_code.risk_patches
    return [risk.risk_id for risk in analysis.premortem_risks if risk.risk_id in wanted and risk.risk_id in patches]


def _key(row: dict) -> tuple[str, str]:
    return str(row.get("label", "")), str(row.get("unit") or "")


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def denominator(unit: str) -> int | None:
    match = DENOMINATOR.search(unit)
    return int(match.group(1)) if match else None


def contrasts(rows: list[dict]) -> list[dict]:
    """Within one variant, compare rows that share a group prefix ("Block 16 · clean" vs "Block 16 · one outlier")."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        label, unit = _key(row)
        if " · " not in label or _number(row.get("value")) is None:
            continue
        groups.setdefault((label.split(" · ")[0], unit), []).append(row)
    found = []
    for (group, unit), items in groups.items():
        if len(items) < 2:
            continue
        values = [_number(item["value"]) for item in items]
        low, high = min(values), max(values)
        found.append({
            "group": group, "unit": unit,
            "items": [{"label": item["label"], "value": item["value"]} for item in items],
            "ratio": high / low if low > 0 else None,
        })
    return found


def compare(baseline: list[dict], variant: list[dict]) -> dict:
    """Delta only where label and unit both match. Rows the control introduces are reported as added."""
    before = {_key(row): row for row in baseline}
    changed, added = [], []
    for row in variant:
        key = _key(row)
        if key not in before:
            added.append(row)
            continue
        old, new = _number(before[key].get("value")), _number(row.get("value"))
        if old is None or new is None or old == new:
            continue
        entry = {"label": key[0], "unit": key[1], "baseline": old, "variant": new, "delta": new - old}
        if denominator(key[1]) is None and old:
            entry["ratio"] = new / old
        changed.append(entry)
    removed = [row for key, row in before.items() if key not in {_key(item) for item in variant}]
    return {"changed": changed, "added": added, "removed": removed}


def _fmt(value) -> str:
    number = _number(value)
    if number is None:
        return str(value)
    return f"{number:.0f}" if number.is_integer() else f"{number:.3g}"


def headline(diff: dict, local: list[dict]) -> str:
    parts = []
    if diff["added"]:
        shown = ", ".join(f"{row['label']} = {_fmt(row['value'])}" + (f" {row.get('unit')}" if denominator(str(row.get("unit") or "")) else "")
                          for row in diff["added"][:3])
        more = f" and {len(diff['added']) - 3} more" if len(diff["added"]) > 3 else ""
        parts.append(f"Adds {len(diff['added'])} measured {'row' if len(diff['added']) == 1 else 'rows'}: {shown}{more}")
    for change in diff["changed"][:3]:
        parts.append(f"{change['label']}: {_fmt(change['baseline'])} → {_fmt(change['variant'])} {change['unit']}".rstrip())
    for item in local[:2]:
        if item["ratio"] and item["ratio"] > 1.05:
            parts.append(f"Within {item['group']}, the largest {item['unit']} is {item['ratio']:.1f}× the smallest")
    return ". ".join(parts) + "." if parts else "No measurable change in this preview."


async def ablate(analysis: AnalysisResponse, risk_ids: list[str]) -> dict:
    selected = ordered(analysis, risk_ids)
    patches = analysis.starter_code.risk_patches
    plans = [("baseline", "No controls", [])]
    if selected:
        plans.append(("selected", "All selected controls", selected))
    if len(selected) > 1:
        plans += [(f"only:{risk}", f"Only {risk}", [risk]) for risk in selected]

    variants = []
    for variant_id, label, ids in plans:  # sequential: the long-context preview shares one local model
        rows, notes = await asyncio.to_thread(run_preview, analysis.hypothesis, [patches[risk] for risk in ids])
        variants.append({"variant_id": variant_id, "label": label, "risk_ids": ids,
                         "results": rows, "notes": notes, "available": bool(rows)})

    by_id = {variant["variant_id"]: variant for variant in variants}
    base = by_id["baseline"]
    titles = {risk.risk_id: risk.title for risk in analysis.premortem_risks}
    controls = []
    for risk in selected:
        variant = by_id.get(f"only:{risk}") or by_id["selected"]
        if not (variant["available"] and base["available"]):
            controls.append({"risk_id": risk, "title": titles.get(risk, risk), "control": patches[risk],
                             "available": False, "changed": [], "added": [], "removed": [], "contrasts": [],
                             "headline": "The preview returned no measurements for this control."})
            continue
        diff = compare(base["results"], variant["results"])
        local = contrasts(variant["results"])
        controls.append({"risk_id": risk, "title": titles.get(risk, risk), "control": patches[risk],
                         "available": True, **diff, "contrasts": local, "headline": headline(diff, local)})

    notes = list(dict.fromkeys(note for variant in variants for note in variant["notes"]))
    notes.append("Deltas are computed only between rows with the same label and unit. Measurements come from the synthetic preview, not from the cited papers.")
    return {"query_id": analysis.query_id, "workload": workload(analysis.hypothesis),
            "selected_risk_ids": selected, "variants": variants, "controls": controls, "notes": notes}


@router.post("/api/benchmark/ablation")
async def benchmark_ablation(request: AblationRequest):
    from .main import load_analysis  # late import: main mounts this router
    analysis = load_analysis(request.query_id)
    known = {risk.risk_id for risk in analysis.premortem_risks}
    unknown = [risk for risk in request.risk_ids if risk not in known]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown risk IDs: {', '.join(unknown[:5])}")
    return await ablate(analysis, request.risk_ids)
