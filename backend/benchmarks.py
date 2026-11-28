import json
import os
import random
import statistics
import urllib.error
import urllib.request
from collections.abc import Iterable
from inspect import getsource
from pathlib import Path

from .schemas import StarterCode


MARKER = "# VERITASLAB_RISK_PATCHES"
_CATALOG_PATH = Path(__file__).resolve().parents[1] / "shared" / "benchmark-controls.json"
_CATALOG = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
CONTROLS = {control: item["patch"] for control, item in _CATALOG.items()}
PROFILES = {
    profile: {control for control, item in _CATALOG.items() if profile in item["scopes"]}
    for profile in ("long-context", "quantization", "generic")
}

CONTEXT_STARTER = r'''"""Synthetic retrieval test. Requires a running local Ollama model."""
import json
import os
import random
import urllib.request

SEEDS = [410]
CHECK_SIMILAR_DISTRACTORS = False
SWEEP_NEEDLE_POSITIONS = False
# VERITASLAB_RISK_PATCHES

def run_trial(seed, position, similar):
    prompt, expected = context_case(seed, position, similar)
    request = urllib.request.Request(
        os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/generate",
        data=json.dumps({
            "model": os.environ.get("OLLAMA_BENCHMARK_MODEL", "qwen2.5:0.5b"),
            "prompt": prompt, "stream": False,
            "options": {"temperature": 0, "seed": seed, "num_ctx": 2048, "num_predict": 18},
        }).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=40) as response:
        answer = json.load(response)["response"].strip()
    return {"seed": seed, "position": position, "similar": similar,
            "expected": expected, "answer": answer, "correct": answer == expected}

# VERITASLAB_CONTEXT_CASE

if __name__ == "__main__":
    positions = (2, 14, 25) if SWEEP_NEEDLE_POSITIONS else (14,)
    for similar in ([False, True] if CHECK_SIMILAR_DISTRACTORS else [False]):
        for seed in SEEDS:
            for position in positions:
                print(json.dumps(run_trial(seed, position, similar)))
'''

QUANTIZATION_STARTER = '''"""Synthetic blockwise signed-int4 error probe. Uses only Python's standard library."""
import json
import random
import statistics

SEEDS = [410]
BLOCK_SIZES = [16]
CHECK_OUTLIERS = False
REPORT_WORST_CASE = False
# VERITASLAB_RISK_PATCHES

def quantize(values, block_size):
    reconstructed = []
    for start in range(0, len(values), block_size):
        block = values[start:start + block_size]
        scale = max(map(abs, block), default=0) / 7 or 1
        reconstructed.extend(round(value / scale) * scale for value in block)
    return reconstructed

if __name__ == "__main__":
    for seed in SEEDS:
        rng = random.Random(seed)
        baseline = [rng.gauss(0, 1) for _ in range(256)]
        for outlier in ([False, True] if CHECK_OUTLIERS else [False]):
            values = baseline.copy()
            if outlier:
                values[8] = 32.0
            for block in BLOCK_SIZES:
                errors = [abs(a-b) for a, b in zip(values, quantize(values, block))]
                row = {"seed": seed, "outlier": outlier, "block_size": block,
                       "mean_absolute_error": statistics.mean(errors)}
                if REPORT_WORST_CASE:
                    row["max_absolute_error"] = max(errors)
                print(json.dumps(row))
'''

GENERIC_STARTER = '''"""Starter control check. Replace generated measurements with your study's data."""
import json
import random
import statistics

SEEDS = [410]
FIXED_EVAL_SPLIT = False
REPORT_WORST_CASE = False
# VERITASLAB_RISK_PATCHES

if __name__ == "__main__":
    for seed in SEEDS:
        rng = random.Random(seed)
        population = [rng.gauss(0, 1) for _ in range(100)]
        holdout = sorted(random.Random(52 if FIXED_EVAL_SPLIT else seed).sample(range(100), 20))
        measured = [population[index] for index in holdout]
        row = {"seed": seed, "sample_count": len(holdout), "indices": holdout,
               "mean": statistics.mean(measured)}
        if REPORT_WORST_CASE:
            row["maximum_absolute_measurement"] = max(map(abs, measured))
        print(json.dumps(row))
'''


def workload(hypothesis: str) -> str:
    topic = hypothesis.casefold()
    if any(term in topic for term in ("quantiz", "kv cache", "kv-cache", "mxfp", "int4")):
        return "quantization"
    if any(term in topic for term in (
        "long-context", "long context", "context window", "context length", "needle-in-a-haystack", "longbench",
    )):
        return "long-context"
    if ("retriev" in topic or "lookup" in topic) and any(term in topic for term in ("needle", "distractor")):
        return "long-context"
    return "generic"


def context_case(seed: int, position: int, similar: bool) -> tuple[str, str]:
    rng = random.Random(seed)
    expected = str(rng.randrange(1_000_000, 9_999_999))
    distractor_positions = sorted(rng.sample([i for i in range(28) if i != position], 12))
    neutral = ["plum", "dune", "shed", "start", "reef", "thaw", "stem", "brush", "dock", "clock", "slate", "stone"]
    similar_keys = ["riven", "rivet", "rivers", "rival", "rider", "riper", "rever", "riverbank", "diver", "quiver", "liver", "giver"]
    other = ["cider", "stove", "maple", "plaza", "mural", "piano", "eagle", "blaze", "flute", "orbit", "maple", "eagle"]
    distractors = dict(zip(distractor_positions, similar_keys if similar else neutral, strict=True))
    records = []
    for row in range(28):
        value = str(rng.randrange(1_000_000, 9_999_999))
        if row == position:
            field, key, value = "access code", "river", expected
        elif row in distractors:
            field, key = "access code", distractors[row]
        else:
            field, key = "inventory quantity", other[row % len(other)]
        records.append(
            f"Record {row+1:02d}: The {field} for the {key} station is {value}. "
            "The station log was moved into an archive for future review."
        )
    prompt = (
        "Read the station records. Return only the seven digit access code for the river station.\n"
        + "\n".join(records)
        + "\nWhat is the seven digit access code for the river station? Reply with only the code."
    )
    return prompt, expected


def starter_for(hypothesis: str, risk_controls: dict[str, str]) -> StarterCode:
    profile = workload(hypothesis)
    template = {
        "quantization": QUANTIZATION_STARTER,
        "long-context": CONTEXT_STARTER.replace("# VERITASLAB_CONTEXT_CASE", getsource(context_case)),
        "generic": GENERIC_STARTER,
    }[profile]
    return StarterCode(
        filename=f"stem2connect_{profile.replace('-', '_')}.py",
        base_code=template,
        benchmark_profile=profile,
        risk_patches={
            risk_id: CONTROLS[control] for risk_id, control in risk_controls.items()
            if control in PROFILES[profile]
        },
    )


def patch_starter(starter: StarterCode, risk_ids: Iterable[str]) -> str:
    enabled = set(risk_ids)
    patches = "\n".join(patch for risk, patch in starter.risk_patches.items() if risk in enabled)
    return starter.base_code.replace(MARKER, patches or MARKER)


def _context_preview(patches: list[str]) -> tuple[list[dict], list[str]]:
    model = os.environ.get("OLLAMA_BENCHMARK_MODEL", "qwen2.5:0.5b")
    root = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    seeds = (410, 411) if CONTROLS["seed_variability"] in patches else (410,)
    positions = (2, 14, 25) if CONTROLS["needle_position"] in patches else (14,)
    conditions = (False, True) if CONTROLS["distractor_similarity"] in patches else (False,)
    result = []
    try:
        for similar in conditions:
            correct = 0
            for seed in seeds:
                for position in positions:
                    prompt, expected = context_case(seed, position, similar)
                    request = urllib.request.Request(
                        f"{root}/api/generate",
                        data=json.dumps({
                            "model": model, "prompt": prompt, "stream": False, "keep_alive": "2m",
                            "options": {"temperature": 0, "seed": seed, "num_ctx": 2048, "num_predict": 18},
                        }).encode(),
                        headers={"Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(request, timeout=20) as response:
                        answer = json.load(response)["response"].strip()
                    correct += answer == expected
            result.append({
                "label": "Similar distractor names" if similar else "Neutral distractor names",
                "value": correct, "unit": f"of {len(positions) * len(seeds)} exact matches",
            })
    except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError):
        return [], ["Start Ollama with the configured benchmark model, or export the script to run locally."]
    return result, [
        f"Synthetic short-context pilot using {model}. Scores are distinct from published RULER results.",
        "The exported script includes raw answers and the full seed sweep when that control is selected.",
    ]


def run_preview(hypothesis: str, patches: list[str]) -> tuple[list[dict], list[str]]:
    """Run only the deterministic numeric controls, without executing generated code."""
    profile = workload(hypothesis)
    if profile == "long-context":
        return _context_preview(patches)

    if profile == "quantization":
        results = []
        seeds = range(410, 417) if CONTROLS["seed_variability"] in patches else (410,)
        block_sizes = (8, 16, 32) if CONTROLS["group_size"] in patches else (16,)
        conditions = ("clean", "one outlier") if CONTROLS["outlier_sensitivity"] in patches else ("clean",)
        for seed in seeds:
            rng = random.Random(seed)
            clean = [rng.gauss(0, 1) for _ in range(256)]
            for condition in conditions:
                sample = clean.copy()
                if condition == "one outlier":
                    sample[8] = 32.0
                for size in block_sizes:
                    errors = []
                    for start in range(0, len(sample), size):
                        group = sample[start:start + size]
                        scale = max(map(abs, group)) / 7 or 1
                        errors.extend(abs(round(value / scale) * scale - value) for value in group)
                    block = f"Block {size}" if seed == 410 else f"Block {size} (seed {seed})"
                    label = f"{block} · {condition}"
                    results.append({"label": label, "value": statistics.mean(errors), "unit": "mean absolute error"})
                    if CONTROLS["error_distribution"] in patches:
                        results.append({"label": f"{label} max", "value": max(errors), "unit": "absolute error"})
        notes = ["Synthetic signed-int4 reconstruction error. This benchmark does not measure inference accuracy or energy."]
        if len(seeds) > 1:
            notes.append("Rows without a seed in their label use the baseline seed 410.")
        return results, notes

    rng = random.Random(410)
    mean = sum(rng.gauss(0, 1) for _ in range(256)) / 256
    return [{"label": "Synthetic control mean", "value": mean, "unit": "arbitrary units"}], [
        "The exported starter records selected holdout indices and repeats. Substitute an appropriate study dataset before drawing conclusions."
    ]
