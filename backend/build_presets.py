"""Regenerate curated evidence and original redraws from the paper PDFs."""
import argparse
import re
import urllib.request
from itertools import pairwise
from pathlib import Path

import pymupdf

from .benchmarks import starter_for
from .schemas import (
    AnalysisResponse,
    AnalysisStats,
    Evidence,
    Figure,
    MatrixRow,
    Paper,
    PaperFinding,
    PaperSetup,
    PaperSource,
    Risk,
    SourceReport,
)

HERE = Path(__file__).resolve().parent

SOURCES = {
    "ruler": ("arXiv:2404.06654v2", "RULER: What's the Real Context Size of Your Long-Context Language Models?",
              "https://arxiv.org/abs/2404.06654v2", "https://arxiv.org/pdf/2404.06654v2", 2024),
    "middle": ("ACL:2024.tacl-1.9", "Lost in the Middle: How Language Models Use Long Contexts",
               "https://aclanthology.org/2024.tacl-1.9/", "https://aclanthology.org/2024.tacl-1.9.pdf", 2024),
    "needlebench-v3": ("arXiv:2407.11963v3", "NeedleBench: Evaluating LLM Retrieval and Reasoning Across Varying Information Densities",
                      "https://arxiv.org/abs/2407.11963v3", "https://arxiv.org/pdf/2407.11963v3", 2025),
    "longbench-v2": ("ACL:2025.acl-long.183", "LongBench v2: Towards Deeper Understanding and Reasoning on Realistic Long-context Multitasks",
                    "https://aclanthology.org/2025.acl-long.183/", "https://aclanthology.org/2025.acl-long.183.pdf", 2025),
    "kivi": ("arXiv:2402.02750", "KIVI: A Tuning-Free Asymmetric 2bit Quantization for KV Cache",
             "https://arxiv.org/abs/2402.02750", "https://arxiv.org/pdf/2402.02750", 2024),
    "kvquant": ("arXiv:2401.18079", "KVQuant: Towards 10 Million Context Length LLM Inference with KV Cache Quantization",
                "https://arxiv.org/abs/2401.18079", "https://arxiv.org/pdf/2401.18079", 2024),
    "skvq-v3": ("arXiv:2405.06219v3", "SKVQ: Sliding-window Key and Value Cache Quantization for Large Language Models",
                "https://arxiv.org/abs/2405.06219v3", "https://arxiv.org/pdf/2405.06219v3", 2024),
    "gear": ("PMLR:kang24a", "GEAR: An Efficient Error Reduction Framework for KV Cache Compression in LLM Inference",
             "https://proceedings.mlr.press/v262/kang24a.html",
             "https://raw.githubusercontent.com/mlresearch/v262/main/assets/kang24a/kang24a.pdf", 2024),
}

QUOTES = {
    "ruler": [
        ("nearly perfect accuracy in the vanilla NIAH test", "CONTEXT", "CLAIM",
         "The vanilla retrieval test produced near-perfect scores in the evaluation."),
        ("to test behaviors beyond searching from context.", "CONTEXT", "SETUP",
         "The broader suite was designed to test tasks beyond retrieval."),
    ],
    "middle": [
        ("degrades when models must access relevant information in the middle of long contexts", "LIMITATION",
         "NEGATIVE_RESULT", "The evaluated models performed worse when relevant information appeared in the middle."),
    ],
    "needlebench-v3": [
        ("the Multi-Needle Reasoning task presents a far greater challenge", "REFUTES", "NEGATIVE_RESULT",
         "At 32K, the study reports lower scores when models must reason across multiple needles."),
        ("every sentence in the input context contains critical information directly related to the target question", "CONTEXT", "SETUP",
         "The separate Ancestral Trace Challenge distributes relevant information throughout its synthetic input."),
    ],
    "longbench-v2": [
        ("the distribution of tasks differs significantly across each length range", "LIMITATION", "LIMITATION",
         "The length bins contain different mixes of tasks. A score change across bins cannot isolate the effect of length."),
        ("model achieves only 57.7% accuracy", "LIMITATION", "NEGATIVE_RESULT",
         "The study reports 57.7% accuracy for its best-performing model, o1-preview."),
    ],
    "kivi": [
        ("key cache should be quantized per-channel and value cache should be quantized per-token", "REFUTES", "CLAIM",
         "The authors recommend per-channel key grouping and per-token value grouping."),
        ("relative error statistics averaged over all layers and all heads", "CONTEXT", "SETUP",
         "Table 2 aggregates relative errors over all layers and heads of Llama-2-13B."),
    ],
    "kvquant": [
        (1, "LIMITATION",
         "SETUP", "The quantization procedure isolates outliers separately for each vector."),
        (7, "CONTEXT", "SETUP",
         "The WikiText-2 evaluation applies per-channel key quantization before rotary position encoding."),
    ],
    "skvq-v3": [
        (2, "CONTEXT", "SETUP",
         "SKVQ applies dynamic clipping after grouping similar channels."),
        (1, "REFUTES", "SETUP",
         "Recent tokens in the sliding window retain higher precision than older quantized tokens."),
    ],
    "gear": [
        ("a sparse matrix S to capture the individual outliers", "CONTEXT", "SETUP",
         "GEAR adds a sparse correction for outlier entries."),
    ],
}


SOURCE_SUMMARIES = {('kvquant', 1): 'KVQuant stores unusually large entries separately for each vector so the remaining entries can use a narrower quantization range.', ('kvquant', 7): 'For the WikiText-2 perplexity comparison, KVQuant quantizes the keys channel by channel before applying rotary position encoding.', ('skvq-v3', 2): 'SKVQ groups channels with similar statistics, then limits the largest values in each group before low-bit encoding.', ('skvq-v3', 1): 'SKVQ reserves a moving high-precision window for the latest entries in the key-value cache.'}


def open_source(key: str, directory: Path) -> pymupdf.Document:
    file = directory / f"{key}{'-v2' if key == 'ruler' else ''}.pdf"
    if not file.is_file():
        with urllib.request.urlopen(SOURCES[key][3], timeout=30) as response:
            file.write_bytes(response.read())
    return pymupdf.open(file)


def page_containing(pages: list[str], *phrases: str) -> int:
    queries = [phrase.casefold() for phrase in phrases]
    for number, text in enumerate(pages, 1):
        if all(query in text.casefold() for query in queries):
            return number
    raise ValueError(f"Unconfirmed paper text: {phrases[0]}")


def pdf_evidence(paper: Paper, pages: list[str], phrase: str, stance: str, page: int | None = None) -> Evidence:
    page = page or page_containing(pages, phrase)
    match = re.search(re.escape(phrase), pages[page - 1], re.IGNORECASE)
    if match is None:
        raise ValueError(f"Unconfirmed quote on page {page} of {paper.title}: {phrase}")
    return Evidence(
        paper_id=paper.paper_id, source_badge=paper.sources[0], stance=stance, quote=match.group(),
        page=page, locator=f"PDF page {page}", url=f"{paper.pdf_url}#page={page}", verified=True,
    )


def build_paper(key: str, directory: Path, setup: PaperSetup) -> tuple[Paper, list[str]]:
    paper_id, title, url, pdf_url, year = SOURCES[key]
    pages = []
    with open_source(key, directory) as document:
        for page in document:
            pages.append(re.sub(r"\s+", " ", page.get_text().replace("\u00ad", "")).strip())

    source = {"ACL": "ACL Anthology", "PMLR": "PMLR"}.get(paper_id.split(":", 1)[0], "arXiv")
    paper = Paper(paper_id=paper_id, title=title, sources=[source], year=year, url=url,
                  pdf_url=pdf_url, setup=setup, provenance="pdf")
    if key == "needlebench-v3":
        paper.source_provenance.append(PaperSource(source="arXiv", external_id=url, url=url,
                                                   pdf_url=pdf_url, venue="TMLR", license="CC BY 4.0"))
    for phrase, stance, kind, summary in QUOTES[key]:
        if isinstance(phrase, int):
            page = phrase
            if not 1 <= page <= len(pages) or not pages[page - 1]:
                raise ValueError(f"Missing source page {page} for {paper.title}")
            edition = "https://arxiv.org/pdf/2401.18079v6" if key == "kvquant" else pdf_url
            source_excerpt = Evidence(paper_id=paper_id, source_badge=source, stance=stance, quote="",
                                      page=page, locator=f"PDF page {page}", url=f"{edition}#page={page}",
                                      verified=False, citation_summary=SOURCE_SUMMARIES[(key, page)])
        else:
            source_excerpt = pdf_evidence(paper, pages, phrase, stance)
        paper.evidence.append(source_excerpt)
        paper.findings.append(PaperFinding(kind=kind, summary=summary, evidence=source_excerpt))
    return paper, pages


def write_chart(path: Path, values: list[float], title: str, subtitle: str, labels: list[str]) -> None:
    document = pymupdf.open()
    page = document.new_page(width=760, height=450)
    page.draw_rect(page.rect, color=None, fill=(0.97, 0.98, 0.99))
    page.insert_text((46, 55), title, fontsize=26, color=(0.05, 0.12, 0.23))
    page.insert_text((46, 84), subtitle, fontsize=13, color=(0.22, 0.30, 0.4))
    minimum = min(values) - 4
    maximum = max(values) + 3
    for row in range(5):
        y = 120 + 60 * row
        page.draw_line((75, y), (720, y), color=(0.8, 0.84, 0.88), width=0.7)
    points = [
        (88 + index * 610 / max(1, len(values) - 1), 365 - 230 * (value - minimum) / (maximum - minimum))
        for index, value in enumerate(values)
    ]
    for before, after in pairwise(points):
        page.draw_line(before, after, color=(0.05, 0.45, 0.55), width=3)
    for (x, y), value, label in zip(points, values, labels, strict=True):
        page.draw_circle((x, y), 5, color=None, fill=(0.05, 0.45, 0.55))
        page.insert_text((x - 17, y - 13), f"{value:.1f}", fontsize=13, color=(0.05, 0.12, 0.23))
        page.insert_text((x - 16, 411), label, fontsize=12, color=(0.22, 0.30, 0.4))
    page.get_pixmap().save(path)
    document.close()


def add_table_chart(paper: Paper, pages: list[str], directory: Path, *, name: str, title: str,
                    caption: str, ceiling: float, labels: list[str], values: list[float], anchors: list[str]) -> None:
    page_number = page_containing(pages, *anchors)
    path = directory / f"{name}.png"
    with pymupdf.open() as document:
        page = document.new_page(width=760, height=450)
        page.draw_rect(page.rect, color=None, fill=(0.97, 0.98, 0.99))
        page.insert_text((46, 55), title, fontsize=25, color=(0.05, 0.12, 0.23))
        page.insert_text((46, 84), caption, fontsize=13, color=(0.22, 0.30, 0.4))
        top, baseline = 130, 368
        for fraction in (0, 0.25, 0.50, 0.75, 1.0):
            y = baseline - (baseline - top) * fraction
            page.draw_line((60, y), (714, y), color=(0.78, 0.82, 0.86), width=0.7)
            page.insert_text((23, y + 4), f"{ceiling * fraction:g}", fontsize=10, color=(0.22, 0.30, 0.4))
        gap = 654 / len(values)
        for index, (label, value) in enumerate(zip(labels, values, strict=True)):
            x = 60 + (index + 0.5) * gap
            y = baseline - (baseline - top) * value / ceiling
            page.draw_rect((x - 37, y, x + 37, baseline), color=None, fill=(0.05, 0.45, 0.55))
            annotation = f"{value:.2f}".rstrip("0").rstrip(".")
            label_width = pymupdf.get_text_length(label, fontsize=13)
            value_width = pymupdf.get_text_length(annotation, fontsize=13)
            page.insert_text((x - value_width / 2, y - 9), annotation, fontsize=13, color=(0.05, 0.12, 0.23))
            page.insert_text((x - label_width / 2, 394), label, fontsize=13, color=(0.22, 0.30, 0.4))
        page.get_pixmap().save(path)
    paper.figures.append(Figure(
        figure_id=name, image_url=f"/static/presets/{path.name}", caption=f"Original redraw. {caption}",
        page=page_number, locator=f"PDF page {page_number}",
    ))


def response(preset_id, hypothesis, papers, rows, risks, controls, warnings):
    return AnalysisResponse(
        query_id=f"preset-{preset_id}", hypothesis=hypothesis, domain="AI and computer systems",
        mode="preset", papers=papers, stats=AnalysisStats(
            papers_analyzed=len(papers), institutes_queried=sorted({source for paper in papers for source in paper.sources}),
        ),
        synthesis_matrix=rows, premortem_risks=risks, starter_code=starter_for(hypothesis, controls),
        source_reports=[
            SourceReport(source=source, state="cached", detail="Curated publisher PDF evidence.")
            for source in sorted({source for paper in papers for source in paper.sources})
        ],
        warnings=warnings,
    )


def build(directory: Path) -> None:
    category_dir = HERE / "presets"
    category_dir.mkdir(exist_ok=True)
    figures_dir = HERE / "static" / "presets"
    figures_dir.mkdir(parents=True, exist_ok=True)

    ruler, ruler_pages = build_paper("ruler", directory, PaperSetup(
        model="gpt-4-1106-preview and other systems", dataset_or_workload="13 synthetic long-context tasks",
        context_length="4K–128K tokens", metric="Task scores and cross-task averages",
    ))
    middle, _ = build_paper("middle", directory, PaperSetup(
        dataset_or_workload="Multi-document QA and key-value retrieval",
        metric="Accuracy by evidence position and context length",
    ))
    needle, needle_pages = build_paper("needlebench-v3", directory, PaperSetup(
        model="Qwen2.5 family and other systems", dataset_or_workload="Single retrieval, multi-retrieval and multi-needle reasoning",
        metric="Overall score by task and language", context_length="32K in Table 1",
    ))
    longbench, longbench_pages = build_paper("longbench-v2", directory, PaperSetup(
        model="10 open-source and 9 proprietary models", dataset_or_workload="503 long-context multiple-choice questions",
        metric="Accuracy by task difficulty and length bin",
    ))
    avg_values = [96.6, 96.3, 95.2, 93.2, 87.0, 81.2]
    expected_table = " ".join(f"{value:.1f}" for value in avg_values)
    average_page = page_containing(ruler_pages, expected_table)
    single_rows = "GPT-4 128K 100.0 100.0 100.0 100.0 100.0 100.0 100.0"
    single_page = page_containing(ruler_pages, single_rows, "vanilla NIAH")
    write_chart(figures_dir / "ruler-averages.png", avg_values, "Performance over longer contexts",
                "Original redraw from RULER Table 3 · 13-task average · GPT-4", ["4K", "8K", "16K", "32K", "64K", "128K"])
    ruler.figures = [Figure(
        figure_id="ruler-redraw-table3", image_url="/static/presets/ruler-averages.png",
        caption="Original redraw of RULER Table 3's GPT-4 cross-task scores. The source is a results table.",
        page=average_page, locator=f"PDF page {average_page}",
    )]
    ruler_scores = [pdf_evidence(ruler, ruler_pages, expected_table, "CONTEXT", average_page),
                    pdf_evidence(ruler, ruler_pages, single_rows, "CONTEXT", single_page)]
    needle_values = [99.90, 98.51, 15.64]
    add_table_chart(
        needle, needle_pages, figures_dir, name="needlebench-task-scores", title="Retrieval and reasoning at 32K",
        caption="NeedleBench Table 1 | Qwen2.5-7B overall task scores", ceiling=100,
        labels=["Single retrieval", "Multi-retrieval", "Multi-needle reasoning"], values=needle_values,
        anchors=["Table 1: Main Results of NeedleBench 32K",
                 "Qwen-2.5-7B 100.00 99.80 {:.2f} 97.70 99.31 {:.2f} 12.65 18.64 {:.2f}".format(*needle_values)],
    )
    difficulty_values = [27.0, 29.2, 25.7]
    add_table_chart(
        longbench, longbench_pages, figures_dir, name="longbench-v2-difficulty", title="Question difficulty changes measured accuracy",
        caption="LongBench v2 Table 2 | Qwen2.5-7B-Instruct zero-shot accuracy (%)", ceiling=100,
        labels=["All questions", "Easy", "Hard"], values=difficulty_values,
        anchors=["Table 2: Evaluation results (%)",
                 "Qwen2.5-7B-Instruct {:.1f} 29.8 {:.1f} 30.7 {:.1f}".format(*difficulty_values)],
    )
    long_risks = [
        Risk(risk_id="RISK_01", severity="HIGH", title="Single retrieval can overstate broader performance",
             description="RULER reports 100.0 for vanilla retrieval and 81.2 across thirteen tasks at 128K for its GPT-4 snapshot.",
             mitigation="Keep a neutral retrieval baseline and compare it with deliberately similar distractor names.",
             enabled_by_default=True, evidence=[*ruler_scores, needle.evidence[0]]),
        Risk(risk_id="RISK_02", severity="MEDIUM", title="Evidence position changes the test",
             description="Lost in the Middle varied where the relevant information appeared.",
             mitigation="Sweep target positions while holding the document layout and expected answer fixed.",
             enabled_by_default=True, evidence=middle.evidence),
        Risk(risk_id="RISK_03", severity="LOW", title="A single synthetic record set is unstable",
             description="Random records can produce case-specific effects.", mitigation="Repeat the probe with a second seed."),
    ]
    long_context = response(
        "long-context", "A model that retrieves one item at 128K tokens can reliably perform every long-context task at 128K.",
        [ruler, needle, middle, longbench],
        [
            MatrixRow(dimension="Single retrieval versus a broader task suite", status="CONFOUNDED",
                      consensus_summary="RULER's GPT-4 reports 100.0 on vanilla retrieval and 81.2 across 13 tasks at 128K.",
                      confounding_factor="RULER compares different task mixes. NeedleBench also finds a gap between single retrieval and multi-needle reasoning at 32K with Qwen2.5-7B.",
                      evidence=[*ruler_scores, needle.evidence[0]]),
            MatrixRow(dimension="What changes when prompts get longer", status="CONFOUNDED",
                      consensus_summary="Lost in the Middle varies evidence position. LongBench v2 reports different task mixes across its length bins.",
                      confounding_factor="Input length, evidence position, and question mix can move independently.",
                      evidence=[middle.evidence[0], longbench.evidence[0]]),
            MatrixRow(dimension="Distractor similarity under matched prompts", status="UNTESTED",
                      consensus_summary="Use a local synthetic test to vary distractor names. This test adds a separate question.",
                      evidence=[ruler.evidence[1]]),
        ],
        long_risks, {"RISK_01": "distractor_similarity", "RISK_02": "needle_position", "RISK_03": "seed_variability"},
        [f"Cached readings. RULER Table 3 is PDF page {average_page}. Appendix E vanilla NIAH is PDF page {single_page}.",
         "The exported Ollama probe uses synthetic records and a local model. Its scores are separate from the papers."],
    )

    kivi, kivi_pages = build_paper("kivi", directory, PaperSetup(
        model="Llama-2-13B in Table 2", precision="Asymmetric 2-bit KV cache",
        dataset_or_workload="Low-bit key and value cache behavior", metric="Relative reconstruction and attention-score errors",
    ))
    kvquant, kvquant_pages = build_paper("kvquant", directory, PaperSetup(
        precision="Low-bit KV activations with dense-and-sparse quantization",
        dataset_or_workload="Long-context LLM inference", metric="WikiText-2 perplexity in Table 1",
    ))
    skvq, _ = build_paper("skvq-v3", directory, PaperSetup(
        precision="Higher precision for recent tokens and lower precision for earlier tokens",
        dataset_or_workload="Language modeling and long-context tasks",
    ))
    gear, gear_pages = build_paper("gear", directory, PaperSetup(
        precision="2-bit and 4-bit with low-rank and sparse corrections",
        dataset_or_workload="GSM8K, AQuA and BBH in Table 1", metric="Task accuracy by method and model",
    ))
    grouping_values = [47.00, 9.60]
    add_table_chart(
        kivi, kivi_pages, figures_dir, name="kivi-key-grouping-errors", title="Key-cache grouping changes attention error",
        caption="KIVI Table 2 | Llama-2-13B relative attention-score error (table units)", ceiling=50,
        labels=["Per-token keys", "Per-channel keys"], values=grouping_values,
        anchors=["Table 2: The relative error statistics",
                 "{:.2f} {:.2f} Attention sparsity".format(*grouping_values)],
    )
    perplexities = [5.68, 5.98, 10.87, 5.87]
    add_table_chart(
        kvquant, kvquant_pages, figures_dir, name="kvquant-wikitext-perplexity", title="Compression method changes perplexity",
        caption="KVQuant Table 1 | LLaMA-7B on WikiText-2 | lower is better", ceiling=12,
        labels=["Baseline", "int4", "int3", "KVQuant 3-bit"], values=perplexities,
        anchors=["PPL KV Cache (GB)", f"baseline {perplexities[0]:.2f} 64.0",
                 f"int4 {perplexities[1]:.2f} 16.0", f"int3 {perplexities[2]:.2f} 12.0",
                 f"KVQuant-3bit {perplexities[3]:.2f} 12.0"],
    )
    gsm_scores = [54.21, 30.17, 54.59]
    add_table_chart(
        gear, gear_pages, figures_dir, name="gear-gsm8k-accuracy", title="Two-bit methods give different results",
        caption="GEAR Table 1 | LLaMA3-8B GSM8K accuracy (%)", ceiling=100,
        labels=["FP16", "KIVI 2-bit", "GEAR 2-bit"], values=gsm_scores,
        anchors=[f"FP16 16 100% {gsm_scores[0]:.2f} 38.19",
                 f"2 21.7% {gsm_scores[1]:.2f} 25.36",
                 f"2 27.6% {gsm_scores[2]:.2f} 38.19"],
    )
    gear_comparison = pdf_evidence(
        gear, gear_pages, f"KIVIg = 64, nb = 64 2 21.7% {gsm_scores[1]:.2f}", "CONTEXT", gear.figures[0].page,
    )
    gear_correction = pdf_evidence(
        gear, gear_pages, f"GEAR(KIVI,g=64) s=2%,r=4 2 27.6% {gsm_scores[2]:.2f}", "CONTEXT", gear.figures[0].page,
    )
    gear_grouping = pdf_evidence(gear, gear_pages, 'To align with grouping of per-channel Key and per-token Value quantization, we leverage a per-vector outlier filtering.', 'CONTEXT', 4)
    gear.evidence.extend([gear_comparison, gear_correction, gear_grouping])
    gear.findings.append(PaperFinding(kind='SETUP', summary="GEAR's KCVT backbone uses channel-wise key grouping and token-wise value grouping. This passage describes the implementation.", evidence=gear_grouping))
    gear.findings.append(PaperFinding(
        kind="NEGATIVE_RESULT", evidence=gear_comparison,
        summary="In GEAR's evaluation, this two-bit KIVI configuration scored 30.17% on GSM8K with LLaMA3-8B.",
    ))
    quant = response(
        "quantization", "A fixed low-bit quantization format works equally well for all elements of the KV cache.",
        [kivi, kvquant, skvq, gear],
        [
            MatrixRow(dimension='Key and value grouping in these studies', status='UNTESTED',
                      consensus_summary="KIVI and the KCVT backbone used by GEAR group keys by channel and values by token. In KVQuant's WikiText-2 evaluation, key quantization occurs before the rotary positional transform.",
                      confounding_factor='This row compares reported setups. The effect of grouping axis alone remains untested across these studies.',
                      evidence=[*kivi.evidence, kvquant.evidence[1], gear_grouping]),
            MatrixRow(dimension="Outliers and shared scales", status="CONFOUNDED",
                      consensus_summary="KVQuant isolates outliers. KIVI varies the direction of grouping for keys and values.",
                      confounding_factor="The quantization algorithms and evaluation setups differ.",
                      evidence=[kivi.evidence[0], kvquant.evidence[0], gear.evidence[0]]),
            MatrixRow(dimension="The same nominal bit width can behave differently", status="CONFOUNDED",
                      consensus_summary="GEAR reports 30.17% for a two-bit KIVI configuration and 54.59% with GEAR corrections on LLaMA3-8B GSM8K. SKVQ retains more precision for recent tokens.",
                      confounding_factor="Methods reserve different amounts of memory for correction or recent tokens. Compare both quality and effective cache size.",
                      evidence=[gear_comparison, gear_correction, skvq.evidence[1]]),
        ],
        [
            Risk(risk_id="RISK_01", severity="HIGH", title="An outlier widens the shared quantization range",
                 description="KVQuant documents separately isolating outliers to address range skew.",
                 mitigation="Compare a clean synthetic vector with the same vector containing a single outlier.",
                 enabled_by_default=True, evidence=[kvquant.evidence[0], gear.evidence[0]]),
            Risk(risk_id="RISK_02", severity="MEDIUM", title="Group size is part of the protocol",
                 description="Grouping decisions differ across techniques.", mitigation="Sweep groups of 8, 16 and 32.",
                 enabled_by_default=True, evidence=kivi.evidence),
            Risk(risk_id="RISK_03", severity="LOW", title="An average can hide a severe element error",
                 description="Local reconstruction errors can vary within a vector.",
                 mitigation="Report the largest element error alongside the mean."),
        ],
        {"RISK_01": "outlier_sensitivity", "RISK_02": "group_size", "RISK_03": "error_distribution"},
        ["Cached publisher excerpts. The runnable preview is a synthetic signed-int4 sensitivity probe, separate from published LLM accuracy."],
    )
    for identifier, item in (("long-context", long_context), ("quantization", quant)):
        (category_dir / f"{identifier}.json").write_text(item.model_dump_json(indent=2) + "\n", encoding="utf-8")
        quotes = sum(bool(evidence.verified and evidence.quote) for paper in item.papers for evidence in paper.evidence)
        notes = sum(bool(evidence.citation_summary) for paper in item.papers for evidence in paper.evidence)
        print(f"{identifier}: {len(item.papers)} papers, {quotes} matched quotes, {notes} cited summaries")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    options = parser.parse_args()
    options.source_directory.mkdir(parents=True, exist_ok=True)
    build(options.source_directory)
