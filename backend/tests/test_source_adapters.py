import asyncio
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import pymupdf as fitz

from backend import datasets, fetcher, parser
from backend.pipeline import cite_quote


def record(title, source, doi=None, query="baseline", rank=1, **values):
    return {
        **fetcher._record(title, doi=doi, **values),
        "source": source, "matched_query": query, "rank": rank,
    }


class DeduplicationTests(unittest.TestCase):
    def test_joins_doi_and_title_fallback_and_retains_provenance(self):
        records = [
            record("Solar-panel efficiency", "OpenAlex", "https://doi.org/10.1234/Work"),
            record("Solar Panel Efficiency", "CORE", query="pitfalls"),
            record("Alternate repository title", "arXiv", "doi:10.1234/WORK",
                   pdf_url="https://arxiv.org/pdf/1234.5678"),
        ]
        papers = fetcher.deduplicate(records, 10)
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0]["doi"], "10.1234/work")
        self.assertEqual(papers[0]["sources"], ["OpenAlex", "CORE", "arXiv"])
        self.assertEqual(papers[0]["matched_queries"], ["baseline", "pitfalls"])
        self.assertEqual(papers[0]["pdf_url"], "https://arxiv.org/pdf/1234.5678")

    def test_preserves_distinct_publications_with_the_same_title(self):
        records = [
            record("Editorial", "OpenAlex", "10.1234/one"),
            record("Editorial", "CORE", "10.1234/two"),
        ]
        self.assertEqual(len(fetcher.deduplicate(records, 10)), 2)

    def test_core_numeric_identifier_survives_typed_source_provenance(self):
        paper, = fetcher.deduplicate([record("Repository work", "CORE", external_id=41)], 1)
        self.assertEqual(paper["source_provenance"][0]["external_id"], "41")

    def test_title_alias_cannot_promote_doi_less_core_text_to_another_work(self):
        origin = "https://core.ac.uk/works/41"
        core = record("Editorial", "CORE", external_id=41, url=origin, year=2025,
                      core_text={"url": origin, "text": "Body of a different work"})
        other = record("Editorial", "OpenAlex", "10.1234/distinct", year=2014)
        paper, = fetcher.deduplicate([other, core], 2)
        self.assertIn("CORE", paper["sources"])
        self.assertIsNone(paper["core_text"])
        standalone, = fetcher.deduplicate([core], 1)
        self.assertEqual(standalone["core_text"], core["core_text"])

    def test_merges_metadata_from_repeat_matches_of_the_same_source_record(self):
        records = [
            record("Paper", "OpenAlex", external_id="open-1", institutions=["Rice University"]),
            record("Paper", "OpenAlex", query="pitfalls", external_id="open-1",
                   institutions=["Rice University", "University of Houston"]),
            record("Paper", "OpenAlex", external_id="open-2", institutions=["Baylor University"]),
            record("Paper", "Semantic Scholar", external_id="s2-1"),
            record("Paper", "Semantic Scholar", query="pitfalls", rank=2, external_id="s2-1",
                   citation_count=0, venue="Verified venue"),
            record("Paper", "Semantic Scholar", query="pitfalls", rank=4, external_id="s2-1",
                   citation_count=9, venue="Alternate venue"),
        ]
        paper, = fetcher.deduplicate(records, 10)
        first, second, third = paper["source_provenance"]
        self.assertEqual(paper["matched_queries"], ["baseline", "pitfalls"])
        self.assertEqual(first["institutions"], ["Rice University", "University of Houston"])
        self.assertEqual(second["institutions"], ["Baylor University"])
        self.assertEqual((third["venue"], third["citation_count"]), ("Verified venue", 0))


class ExtractionTests(unittest.TestCase):
    def test_pdf_recovers_lettered_appendices_without_importing_references(self):
        for split_heading in (True, False):
            with self.subTest(split_heading=split_heading), fitz.open() as document:
                page = document.new_page()
                page.insert_text((65, 50), "Original evidence is unchanged.")
                page.insert_text((65, 100), "References")
                page.insert_text((65, 125), "A. Bibliography title continuation")
                page = document.new_page()
                page.insert_text((65, 28), "A. Collins et al.: Field Measurements", fontname="hebo")
                page.insert_text((510, 28), "19", fontname="hebo")
                page.insert_text((65, 50), "A", fontname="hebo")
                page.insert_text((65, 66), "A bold title on a different baseline", fontname="hebo")
                page.insert_text((65, 95), "Keep this reference continuation excluded.")
                page = document.new_page()
                if split_heading:
                    page.insert_text((65, 50), "A", fontname="hebo")
                    page.insert_text((87, 50), "Additional Measurements", fontname="hebo")
                else:
                    page.insert_text((65, 50), "A. Additional Measurements", fontname="hebo")
                page.insert_text((65, 93), "The measured query latency was 2.77 seconds.")
                next_page = document.new_page()
                next_page.insert_text((65, 50), "B. Uncertainty on Qwen-2.5", fontname="hebo")
                next_page.insert_text((65, 93), "Paired trials found a small between-run variation.")
                result = parser.parse_pdf(document.tobytes(), "letters")
                first, appendix, continuation = result["pages"]
                self.assertEqual((first["page"], appendix["page"], continuation["page"]), (1, 3, 4))
                self.assertEqual(first["text"], "Original evidence is unchanged.")
                self.assertEqual(appendix["section"], "A Additional Measurements" if split_heading else "A. Additional Measurements")
                self.assertEqual(appendix["locator"], "PDF page 3")
                self.assertIn("The measured query latency was 2.77 seconds.", appendix["text"])
                self.assertEqual(continuation["section"], "B. Uncertainty on Qwen-2.5")

    def test_pdf_keeps_exact_pages_and_removes_reference_continuation(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(parser, "FIGURE_DIR", Path(directory)):
            with fitz.open() as document:
                page = document.new_page()
                page.insert_text((65, 60), "Methods")
                page.insert_text((65, 85), "Audit text remains on page one.")
                page.draw_rect(fitz.Rect(75, 100, 315, 250))
                page.insert_text((75, 274), "Figure 1. Observed value distribution.")
                page.insert_text((65, 350), "References")
                page.insert_text((65, 378), "Reference is excluded.")
                page = document.new_page()
                page.insert_text((65, 60), "Reference continues.")
                page.insert_text((65, 85), "Appendix A. Additional experiments")
                page.insert_text((65, 110), "Retain this observation on page two.")
                result = parser.parse_pdf(document.tobytes(), "example")

            first, second = result["pages"]
            self.assertEqual((first["page"], second["page"]), (1, 2))
            self.assertIn("Audit text remains on page one.", first["text"])
            self.assertIn("Retain this observation on page two.", second["text"])
            self.assertNotIn("Reference", first["text"] + second["text"])
            figure, = result["figures"]
            self.assertEqual((figure["page"], figure["caption"]), (1, "Figure 1. Observed value distribution."))
            self.assertTrue((Path(directory) / Path(figure["image_url"]).name).exists())

    def test_pdf_duplicate_caption_keeps_figure_slots_for_distinct_labels_and_pages(self):
        with fitz.open() as document:
            page = document.new_page()
            page.draw_rect(fitz.Rect(75, 100, 315, 190))
            page.insert_text((75, 214), "Figure 1. First caption for these observations.")
            page.insert_text((75, 244), "Fig. 1. Repeated caption for the same figure.")
            page.draw_rect(fitz.Rect(75, 340, 315, 430))
            page.insert_text((75, 454), "Figure 2. A distinct figure on the same page.")
            page = document.new_page()
            page.draw_rect(fitz.Rect(75, 100, 315, 190))
            page.insert_text((75, 214), "Figure 1. Independent figure on the next page.")
            data = document.tobytes()

        with tempfile.TemporaryDirectory() as directory, patch.object(parser, "FIGURE_DIR", Path(directory)), patch.object(
            parser, "FIGURE_LIMIT", 3,
        ), patch.object(parser, "_write_crop", wraps=parser._write_crop) as render:
            result = parser.parse_pdf(data, "same-page-caption")

        self.assertEqual([call.args[3:] for call in render.call_args_list], [(1, "1"), (1, "2"), (2, "1")])
        self.assertEqual([item["caption"] for item in result["figures"]], [
            "Figure 1. First caption for these observations.",
            "Figure 2. A distinct figure on the same page.",
            "Figure 1. Independent figure on the next page.",
        ])
        self.assertEqual(len({item["figure_id"] for item in result["figures"]}), 3)
        self.assertIn("Fig. 1. Repeated caption for the same figure.", result["pages"][0]["text"])

    def test_pdf_duplicate_caption_can_retry_a_failed_first_render(self):
        with fitz.open() as document:
            page = document.new_page()
            page.draw_rect(fitz.Rect(75, 100, 315, 190))
            page.insert_text((75, 214), "Figure 1. First caption with a failed render.")
            page.insert_text((75, 244), "Figure 1. Later caption for the same figure.")
            page.insert_text((75, 274), "Figure 1. Another caption after the successful render.")
            data = document.tobytes()

        image_url = "/static/figures/recovered.png"
        with patch.object(parser, "_write_crop", side_effect=[OSError(), image_url, image_url]) as render:
            result = parser.parse_pdf(data, "retry-caption")

        self.assertEqual([call.args[3:] for call in render.call_args_list], [(1, "1"), (1, "1")])
        figure, = result["figures"]
        self.assertEqual((figure["page"], figure["caption"], figure["image_url"]), (
            1, "Figure 1. Later caption for the same figure.", image_url,
        ))

    def test_jats_uses_structure_instead_of_inventing_pages(self):
        result = parser.parse_jats(b"""<article xmlns:xlink="http://www.w3.org/1999/xlink">
          <front><article-meta><abstract><p>Verified abstract.</p></abstract></article-meta></front>
          <body><sec><title>Results</title><p>One finding is retained.</p>
            <fig id="f1"><label>Figure 1</label><caption><p>Paired observations.</p></caption>
              <graphic xlink:href="f1.png"/></fig>
          </sec></body>
          <back><ref-list><ref><mixed-citation>Removed citation.</mixed-citation></ref></ref-list></back>
        </article>""", {"f1.png": "https://example.org/f1.png"})
        self.assertTrue(result["has_body"])
        self.assertEqual([part["locator"] for part in result["pages"]], ["Abstract", "Results"])
        self.assertTrue(all(part["page"] is None for part in result["pages"]))
        figure, = result["figures"]
        self.assertEqual((figure["page"], figure["locator"]), (None, "Figure 1"))
        self.assertNotIn("Removed citation.", str(result))


class VerifiedPdfMirrorTests(unittest.IsolatedAsyncioTestCase):
    doi = "10.18653/v1/2025.findings-emnlp.538"
    publisher = "https://aclanthology.org/2025.findings-emnlp.538.pdf"
    mirror_pdf = "https://eprints.gla.ac.uk/363276/1/363276.pdf"
    quote = "Table 8 reports P99 Latency 2.98 seconds for this benchmark."
    parsed = {
        "pages": [{"page": 15, "locator": "PDF page 15", "text": quote}],
        "figures": [],
        "fulltext_format": "pdf",
    }

    def setUp(self):
        self.paper = {
            "doi": self.doi, "paper_id": "paper-3ce6806c000e866eb421", "title": "SOLAR",
            "pdf_url": self.publisher, "url": f"https://doi.org/{self.doi}",
            "sources": ["OpenAlex"], "abstract": "The abstract lacks the requested measurement.",
            "source_provenance": [{"source": "OpenAlex", "pdf_url": self.publisher, "license": "cc-by"}],
        }

    async def test_matching_copy_keeps_study_id_and_links_to_the_pdf_actually_read(self):
        data = b"%PDF-test bytes"
        mirror, _ = parser.VERIFIED_PDF_MIRRORS[self.doi]
        known = {self.doi: (mirror, hashlib.sha256(data).hexdigest())}
        with patch.dict(parser.VERIFIED_PDF_MIRRORS, known), patch.object(
            parser, "_download", side_effect=[TimeoutError(), (data, self.mirror_pdf)],
        ) as download, patch.object(parser, "parse_pdf", return_value=self.parsed) as parse:
            result = await parser.load_paper(self.paper)

        self.assertEqual([call.args[1] for call in download.call_args_list], [self.publisher, self.mirror_pdf])
        parse.assert_called_once_with(data, self.paper["paper_id"], self.mirror_pdf)
        self.assertEqual((result["paper_id"], result["doi"], result["url"], result["pdf_url"]),
                         (self.paper["paper_id"], self.doi, self.paper["url"], self.mirror_pdf))
        self.assertEqual(result["source_provenance"], [*self.paper["source_provenance"], mirror])
        self.assertEqual(result["license"], "cc-by")
        evidence = cite_quote(result, self.quote, "PDF page 15")
        self.assertIsNotNone(evidence)
        self.assertEqual(evidence.url, self.mirror_pdf + "#page=15")

    async def test_digest_mismatch_never_reaches_the_parser(self):
        with patch.object(
            parser, "_download", side_effect=[TimeoutError(), (b"%PDF-changed", self.mirror_pdf)],
        ), patch.object(parser, "parse_pdf") as parse:
            result = await parser.load_paper(self.paper)

        parse.assert_not_called()
        self.assertEqual(result["provenance"], "abstract")
        self.assertEqual(result["source_provenance"], self.paper["source_provenance"])
        self.assertIn("The institutional PDF did not match the verified publisher copy.", result["retrieval_notes"])

    async def test_unrelated_doi_never_attempts_the_known_copy(self):
        with patch.object(parser, "_download", side_effect=TimeoutError()) as download:
            result = await parser.load_paper({**self.paper, "doi": "10.18653/v1/2025.findings-emnlp.539"})

        self.assertEqual([call.args[1] for call in download.call_args_list], [self.publisher])
        self.assertEqual(result["provenance"], "abstract")

    async def test_original_candidate_takes_priority_without_a_mirror_download(self):
        with patch.object(parser, "_download", return_value=(b"primary PDF", self.publisher)) as download, patch.object(
            parser, "parse_pdf", return_value=self.parsed,
        ):
            result = await parser.load_paper(self.paper)

        self.assertEqual([call.args[1] for call in download.call_args_list], [self.publisher])
        self.assertEqual(result["pdf_url"], self.publisher)
        self.assertEqual(result["source_provenance"], self.paper["source_provenance"])

    async def test_original_download_count_remains_bounded(self):
        alternates = ["https://arxiv.org/pdf/1234.5678", "https://example.edu/alternate.pdf"]
        with patch.object(parser, "_download", side_effect=TimeoutError()) as download:
            result = await parser.load_paper({**self.paper, "pdf_urls": alternates})

        self.assertEqual([call.args[1] for call in download.call_args_list], [self.publisher, *alternates])
        self.assertEqual(result["provenance"], "abstract")


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_core_inline_fallback_keeps_its_own_source_locator_after_deduplication(self):
        finding = "During the analysis, p<q and r>t described a strict ordering of the measured values."
        source = "https://core.ac.uk/works/41"
        abstract = "A short abstract about the planned measurements."
        padding = "The researchers recorded every parallel measurement in the protocol. " * 66
        pdf_url = "https://arxiv.org/pdf/1706.03762"
        upstream = {"results": [{
            "title": "Shared paper", "doi": "10.1234/shared", "id": 41, "abstract": abstract,
            "fullText": padding + finding, "downloadUrl": pdf_url,
        }]}
        origin = httpx.MockTransport(lambda request: httpx.Response(200, json=upstream))
        async with httpx.AsyncClient(transport=origin) as client:
            rows, report = await fetcher._search_provider(client, "CORE", fetcher._core, ["energy"], 4)
        paper, = fetcher.deduplicate([
            record("Shared paper", "OpenAlex", "10.1234/shared", url="https://openalex.org/W42"), *rows,
        ], 1)
        self.assertEqual(report["state"], "ok")
        self.assertEqual(paper["url"], "https://openalex.org/W42")

        with patch.object(parser, "_download", side_effect=ValueError("No readable PDF")):
            document = await parser.load_paper(paper)
        self.assertEqual(document["fulltext_format"], "core_text")
        self.assertEqual(document["figures"], [])
        self.assertTrue(all(page["page"] is None and len(page["text"]) <= 2700 for page in document["pages"]))
        self.assertIsNone(cite_quote(document, finding, "CORE text · part 1"))
        evidence = cite_quote(document, finding, "CORE text · part 2")
        self.assertIsNotNone(evidence)
        self.assertEqual((evidence.quote, evidence.page, evidence.url), (finding, None, source))

        with patch.object(parser, "_download", return_value=(b"pdf", pdf_url)), patch.object(
            parser, "parse_pdf", return_value={"pages": [{"page": 1}], "fulltext_format": "pdf"},
        ):
            document = await parser.load_paper(paper)
        self.assertEqual(document["fulltext_format"], "pdf")

    async def test_core_access_notice_and_repeated_abstract_remain_abstract_only(self):
        abstract = "This is a provider abstract with no published findings. " * 7
        for text in ("Not available for public API users.", "Full text is not available for public API users",
                     abstract, f"Abstract: {abstract}", "  ", None):
            with self.subTest(text=text):
                upstream = {"results": [{"id": 41, "title": "Paper", "abstract": abstract, "fullText": text}]}
                origin = httpx.MockTransport(lambda request: httpx.Response(200, json=upstream))
                async with httpx.AsyncClient(transport=origin) as client:
                    rows, _ = await fetcher._search_provider(client, "CORE", fetcher._core, ["energy"], 4)
                paper, = fetcher.deduplicate(rows, 1)
                document = await parser.load_paper(paper)
                self.assertEqual(document["provenance"], "abstract")
                self.assertEqual([page["locator"] for page in document["pages"]], ["Abstract"])

    async def test_core_truncated_jats_closer_is_excluded_from_citable_abstract(self):
        opening = "A measured score uses x &lt; y when comparing the same benchmark."
        finding = "The reported method preserves accuracy on the benchmark across two model sizes."
        upstream = {"results": [{"id": 41, "title": "Paper", "abstract": f"{opening} {finding}</jats:p"}]}
        origin = httpx.MockTransport(lambda request: httpx.Response(200, json=upstream))
        async with httpx.AsyncClient(transport=origin) as client:
            rows, _ = await fetcher._search_provider(client, "CORE", fetcher._core, ["accuracy"], 4)
        paper, = fetcher.deduplicate(rows, 1)
        document = await parser.load_paper(paper)
        self.assertEqual(document["pages"][0]["text"], f"{opening.replace('&lt;', '<')} {finding}")
        quote = cite_quote(document, finding, "Abstract")
        self.assertTrue(quote.verified)
        self.assertEqual(quote.url, "https://core.ac.uk/works/41")
        self.assertIsNone(cite_quote(document, f"{finding}</jats:p", "Abstract"))

    async def test_openalex_institutions_and_semantic_scholar_metrics_keep_provider_attribution(self):
        doi = "10.1234/metadata"
        pdf = "https://example.org/metadata.pdf"
        publisher = "https://example.org/metadata"

        def reply(request):
            if request.url.host == "api.openalex.org":
                self.assertIn("authorships", request.url.params["select"].split(","))
                return httpx.Response(200, json={"results": [{
                    "id": "https://openalex.org/W1234", "title": "Provider metadata", "doi": doi,
                    "best_oa_location": {"pdf_url": pdf, "landing_page_url": publisher, "license": "cc-by"},
                    "authorships": [
                        {"institutions": [{"display_name": "Rice University"}, None]},
                        {"institutions": None}, None,
                        {"institutions": [{"display_name": "Rice University"},
                                          {"display_name": "University  of Houston"}, {"display_name": "  "}]},
                    ],
                }, {"title": "Unaffiliated paper", "authorships": None}]})
            self.assertEqual(request.url.host, "api.semanticscholar.org")
            self.assertTrue({"venue", "citationCount", "openAccessPdf"} <= set(request.url.params["fields"].split(",")))
            return httpx.Response(200, json={"data": [{
                "paperId": "s2-paper", "title": "Provider metadata", "externalIds": {"DOI": doi},
                "url": "https://www.semanticscholar.org/paper/s2-paper", "venue": " Test Journal ",
                "citationCount": 27,
            }, {"title": "Unaffiliated paper", "venue": "  ", "citationCount": True},
                {"title": "Uncited paper", "citationCount": 0},
                {"title": "Unknown count", "citationCount": None}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            with patch.object(fetcher.semantic_pacer, "wait", return_value=None):
                openalex, first = await fetcher._search_provider(client, "OpenAlex", fetcher._openalex, ["initial"], 4)
                semantic, second = await fetcher._search_provider(
                    client, "Semantic Scholar", fetcher._semantic_scholar, ["edge cases"], 4,
                )

        self.assertEqual((first["state"], second["state"]), ("ok", "ok"))
        papers = {paper["title"]: paper for paper in fetcher.deduplicate([*openalex, *semantic], 4)}
        shared = papers["Provider metadata"]
        self.assertEqual(shared["matched_queries"], ["initial", "edge cases"])
        self.assertEqual(shared["pdf_url"], pdf)
        self.assertEqual(shared["source_provenance"], [
            {"source": "OpenAlex", "external_id": "https://openalex.org/W1234", "url": publisher,
             "pdf_url": pdf, "license": "cc-by", "institutions": ["Rice University", "University of Houston"],
             "venue": None, "citation_count": None},
            {"source": "Semantic Scholar", "external_id": "s2-paper",
             "url": "https://www.semanticscholar.org/paper/s2-paper", "pdf_url": None, "license": None,
             "institutions": [], "venue": "Test Journal", "citation_count": 27},
        ])
        for origin in papers["Unaffiliated paper"]["source_provenance"]:
            self.assertEqual(origin["institutions"], [])
            self.assertIsNone(origin["venue"])
            self.assertIsNone(origin["citation_count"])
        self.assertEqual(papers["Uncited paper"]["source_provenance"][0]["citation_count"], 0)
        self.assertIsNone(papers["Unknown count"]["source_provenance"][0]["citation_count"])

    async def test_reports_partial_provider_coverage(self):
        async def fake_adapter(client, query, limit):
            if query == "pitfalls":
                request = httpx.Request("GET", "https://example.org/search")
                response = httpx.Response(429, request=request)
                response.raise_for_status()
            return [fetcher._record("Retained literature")]

        results, source = await fetcher._search_provider(None, "Example", fake_adapter, ["baseline", "pitfalls"], 2)
        self.assertEqual(len(results), 1)
        self.assertEqual(source["state"], "partial")
        self.assertEqual(source["queries"][1]["state"], "rate_limited")

    async def test_rate_limit_stops_remaining_queries_for_same_provider(self):
        requests = []

        def respond(request):
            requests.append(request.url.params["query"])
            return httpx.Response(429, headers={"Retry-After": "15"})

        with (
            patch.object(fetcher, "semantic_pacer", fetcher._Pacer(0)),
            patch.dict(fetcher._PROVIDER_GATES, {"Semantic Scholar": fetcher._ProviderGate(single_request=True)}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                matches, report = await fetcher._search_provider(
                    client, "Semantic Scholar", fetcher._semantic_scholar, ["baseline", "pitfalls"], 2,
                )

        self.assertEqual(requests, ["baseline"])
        self.assertEqual(matches, [])
        self.assertEqual(report["state"], "rate_limited")
        self.assertIn("0/2 queries completed", report["detail"])
        self.assertIn("Remaining queries skipped after HTTP 429", report["detail"])
        self.assertEqual(report["queries"], [
            {"query": "baseline", "state": "rate_limited", "count": 0, "detail": "HTTP 429 from provider"},
            {"query": "pitfalls", "state": "deferred", "count": 0, "detail": "Remaining queries skipped after HTTP 429"},
        ])

    async def test_dataset_failure_returns_labeled_catalog_link(self):
        async def unavailable(*_):
            raise TimeoutError

        fallback = datasets.dataset_catalog()["datasets"][0]
        results, source = await datasets._search(None, "forest", "Kaggle", unavailable, fallback)
        self.assertEqual(results, [fallback])
        self.assertEqual(results[0]["kind"], "catalog")
        self.assertEqual(source["state"], "unavailable")

    async def test_fulltext_rejects_urls_outside_research_repositories(self):
        for value in ("http://arxiv.org/pdf/1706.03762", "https://127.0.0.1/", "https://arxiv.org.example.com/"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                await parser._assert_public(value)


class DataGovDatasetTests(unittest.IsolatedAsyncioTestCase):
    async def test_keyless_search_uses_public_data_gov_catalog_and_filters_access(self):
        def reply(request):
            self.assertEqual(request.url.host, "catalog.data.gov")
            self.assertEqual(request.url.path, "/search")
            self.assertEqual(request.url.params["q"], "drinking water")
            self.assertEqual(request.url.params["access_level"], "public")
            self.assertEqual(request.headers["Accept"], "application/json")
            self.assertNotIn("X-Api-Key", request.headers)
            return httpx.Response(200, json={"results": [
                {"slug": "sdwisfed-drinking-water-data", "title": "SDWISFED Drinking Water Data", "access_level": "public"},
                {"slug": "restricted", "title": "Restricted record", "access_level": "restricted public"},
            ]})

        with patch.dict(os.environ, {"DATA_GOV_API_KEY": ""}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                rows = await datasets._data_gov(client, "drinking water")
        self.assertEqual([row["url"] for row in rows], [
            "https://catalog.data.gov/dataset/sdwisfed-drinking-water-data",
        ])

    async def test_configured_key_stays_on_gsa_and_keeps_its_rate_limit(self):
        requests = []

        def reply(request):
            requests.append(request)
            self.assertEqual(request.url.host, "api.gsa.gov")
            self.assertEqual(request.url.path, "/technology/datagov/v4/search")
            self.assertEqual(request.headers["X-Api-Key"], "fixture-key")
            return httpx.Response(429)

        catalog = next(row for row in datasets.dataset_catalog()["datasets"] if row["provider"] == "Data.gov")
        with patch.dict(os.environ, {"DATA_GOV_API_KEY": "fixture-key"}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                rows, source = await datasets._search(client, "water", "Data.gov", datasets._data_gov, catalog)
        self.assertEqual(len(requests), 1)
        self.assertEqual(rows, [catalog])
        self.assertEqual(source["state"], "rate_limited")


class NasaDatasetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.catalog = next(row for row in datasets.dataset_catalog()["datasets"] if row["provider"] == "NASA Earthdata")

    async def search(self, reply):
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            return await asyncio.wait_for(
                datasets._search(client, "air pollution", "NASA Earthdata", datasets._nasa, self.catalog), 1,
            )

    @staticmethod
    def response(compact):
        if compact:
            return httpx.Response(200, json={"feed": {"entry": [
                {"id": "C1234-LARC_CLOUD", "title": "Air study", "summary": "Compact overview"},
            ]}})
        return httpx.Response(200, json={"items": [
            {"meta": {"concept-id": "C1234-LARC_CLOUD"}, "umm": {"EntryTitle": "Air study", "Abstract": "Full overview"}},
        ]})

    async def test_fast_primary_or_empty_primary_uses_one_request(self):
        for empty in (False, True):
            with self.subTest(empty=empty):
                calls = []

                def reply(request):
                    calls.append(request.url.path)
                    self.assertEqual(request.url.params["keyword"], "air pollution")
                    self.assertEqual(request.url.params["page_size"], "5")
                    self.assertEqual(request.headers["Client-Id"], "veritaslab")
                    return httpx.Response(200, json={"items": []}) if empty else self.response(False)

                rows, source = await self.search(reply)
                self.assertEqual(calls, ["/search/collections.umm_json"])
                self.assertEqual(source["state"], "no_results" if empty else "ok")
                self.assertEqual(rows[0]["kind"], "catalog" if empty else "result")

    async def test_alternate_wins_when_primary_stalls(self):
        canceled = asyncio.Event()

        async def reply(request):
            if request.url.path.endswith(".umm_json"):
                try:
                    await asyncio.Event().wait()
                finally:
                    canceled.set()
            return self.response(True)

        with patch.object(datasets, "NASA_ALTERNATE_DELAY", 0.01):
            rows, source = await self.search(reply)
        self.assertTrue(canceled.is_set())
        self.assertEqual(source["state"], "ok")
        self.assertEqual(rows[0]["url"], "https://search.earthdata.nasa.gov/search/granules?p=C1234-LARC_CLOUD")
        self.assertEqual(rows[0]["description"], "Compact overview")

    async def test_waits_for_healthy_primary_after_the_alternate_stalls(self):
        started, canceled = asyncio.Event(), asyncio.Event()

        async def reply(request):
            if request.url.path.endswith(".umm_json"):
                await started.wait()
                return self.response(False)
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                canceled.set()

        with patch.object(datasets, "NASA_ALTERNATE_DELAY", 0.01):
            rows, source = await self.search(reply)
        self.assertTrue(canceled.is_set())
        self.assertEqual(source["state"], "ok")
        self.assertEqual(rows[0]["description"], "Full overview")

    async def test_definitive_http_error_or_total_failure_retains_catalog_status(self):
        for status_code, expected, attempts in ((429, "rate_limited", 1), (503, "unavailable", 2)):
            with self.subTest(code=status_code):
                calls = []

                def reply(request):
                    calls.append(request.url.path)
                    return httpx.Response(status_code)

                rows, source = await self.search(reply)
                self.assertEqual(len(calls), attempts)
                self.assertEqual(rows, [self.catalog])
                self.assertEqual(source["state"], expected)


class WhoDatasetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.catalog = next(row for row in datasets.dataset_catalog()["datasets"] if row["provider"] == "WHO GHO")

    async def search(self, query, indicators=None, *, status_code=200):
        def reply(request):
            self.assertEqual(request.url.path, "/api/Indicator")
            return httpx.Response(status_code, json={"value": indicators or []})

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            return await datasets._search(client, query, "WHO GHO", datasets._who, self.catalog)

    async def test_quantization_preset_rejects_unrelated_provider_indicators(self):
        # Actual WHO response titles from the preset's old substring-OR query.
        indicators = [
            {"IndicatorCode": "AIR_3",
             "IndicatorName": "Percentage of the total population living in cities > 100'000 inhabitants"},
            {"IndicatorCode": "AIR_3_1",
             "IndicatorName": "Percent of urban inhabitants living in cities covered by PM measurements"},
            {"IndicatorCode": "Camp_aud_research", "IndicatorName": "Formative research was conducted"},
            {"IndicatorCode": "CCH_SURVEY_SURVEILLANCE_WHICH_METEOROLOGICAL",
             "IndicatorName": "Existence of a health surveillance system which includes meteorological information"},
            {"IndicatorCode": "FINPROTECTION_IMP_BNLFHU_TOT_HH",
             "IndicatorName": "Households pushed below or further below a relative poverty line "
                              "(reflecting basic needs: food, housing, utilities - developed by WHO/Europe) "
                              "by out-of-pocket payments (%, national)"},
        ]
        rows, status = await self.search("fixed low-bit quantization format works", indicators)
        self.assertEqual(rows, [self.catalog])
        self.assertEqual(status["state"], "no_results")
        self.assertIn("Official catalog link shown", status["detail"])

    async def test_health_query_prefers_more_matching_title_words(self):
        indicators = [
            {"IndicatorCode": "CHILDMORT10TO19", "IndicatorName": "Adolescent mortality rate (per 1 000 age specific cohort)"},
            {"IndicatorCode": "MATERNAL_RATE", "IndicatorName": "Maternal mortality rate"},
            {"IndicatorCode": "MDG_0000000026", "IndicatorName": "Maternal mortality ratio (per 100 000 live births)"},
        ]
        rows, status = await self.search("maternal mortality ratio", indicators)
        self.assertEqual(status["state"], "ok")
        self.assertEqual([row["title"] for row in rows], [
            "Maternal mortality ratio (per 100 000 live births)", "Maternal mortality rate",
        ])

    async def test_long_query_keeps_filters_within_who_node_limit_and_deduplicates(self):
        clause_sizes = []
        indicator = {
            "IndicatorCode": "MDG_0000000026",
            "IndicatorName": "Maternal mortality ratio (per 100 000 live births)",
        }

        def reply(request):
            clause_count = request.url.params["$filter"].count("contains(")
            clause_sizes.append(clause_count)
            if clause_count > 10:
                return httpx.Response(400)
            return httpx.Response(200, json={"value": [indicator]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            rows = await datasets._who(client, "maternal mortality ratio adolescent pregnancy births")
        self.assertEqual(sorted(clause_sizes), [6, 10])
        self.assertEqual([row["title"] for row in rows], [indicator["IndicatorName"]])

    async def test_single_health_keyword_matches_whole_title_words(self):
        indicators = [
            {"IndicatorCode": "MALARIA_EST_INCIDENCE", "IndicatorName": "Malaria incidence (per 1000 population at risk)"},
            {"IndicatorCode": "SUBSTRING_TEST", "IndicatorName": "Recorded nonmalarial fever cases"},
        ]
        rows, status = await self.search("malaria", indicators)
        self.assertEqual(status["state"], "ok")
        self.assertEqual([row["title"] for row in rows], ["Malaria incidence (per 1000 population at risk)"])

    async def test_empty_result_and_provider_failure_keep_distinct_states(self):
        for status_code, expected in ((200, "no_results"), (429, "rate_limited"), (503, "unavailable")):
            with self.subTest(status_code=status_code):
                rows, status = await self.search("maternal mortality", status_code=status_code)
                self.assertEqual(rows, [self.catalog])
                self.assertEqual(status["state"], expected)

    async def test_unrecognized_provider_response_is_unavailable(self):
        rows, status = await self.search("maternal mortality", {"invalid": "list expected"})
        self.assertEqual(rows, [self.catalog])
        self.assertEqual(status["state"], "unavailable")

    async def test_multiple_substrings_do_not_count_as_whole_words(self):
        indicators = [
            {"IndicatorCode": "SUBSTRING_TEST", "IndicatorName": "Supplementary information below the poverty threshold"},
        ]
        rows, status = await self.search("format low", indicators)
        self.assertEqual(rows, [self.catalog])
        self.assertEqual(status["state"], "no_results")

    async def test_empty_query_keeps_default_who_catalog_without_network(self):
        with patch.object(datasets.httpx, "AsyncClient", side_effect=AssertionError("Unexpected network request")):
            result = await datasets.search_datasets(" ")
        self.assertIn(self.catalog, result["datasets"])
        self.assertEqual(next(row["state"] for row in result["sources"] if row["source"] == "WHO GHO"), "catalog")
