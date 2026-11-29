import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from backend import fetcher, pipeline


DOI = "10.3390/agronomy15020379"
PREPRINT = "10.48550/arxiv.1102.1523"
PUBLISHED = "10.1109/mcse.2011.37"


def record(title, doi, **fields):
    return fetcher._record(title, doi=doi, **fields)


class RequestedDoiTests(unittest.IsolatedAsyncioTestCase):
    def test_parse_original_question_and_keep_balanced_parentheses(self):
        question = (
            "Compare (10.3390/Agronomy15020379), doi:10.1016/S0735(98)00347-7; "
            "see https://doi.org/10.1109%2FMCSE.2011.37. Compare DOI 10.3390/agronomy15020379."
        )
        self.assertEqual(
            fetcher.requested_dois_in(question), (DOI, "10.1016/s0735(98)00347-7", PUBLISHED),
        )
        self.assertEqual(fetcher.requested_dois_in("Compare an irrigation volume of 75%."), ())

    async def test_merged_work_supplies_the_requested_edition_only(self):
        canonical = {
            "id": "https://openalex.org/W123", "doi": f"https://doi.org/{PUBLISHED}",
            "title": "Scientific calculation", "publication_year": 2011,
            "abstract_inverted_index": {"Publisher-only": [0], "abstract": [1]},
            "best_oa_location": {
                "doi": f"https://doi.org/{PREPRINT}", "is_oa": True,
                "pdf_url": "https://arxiv.org/pdf/1102.1523", "license": "cc-by",
            },
            "locations": [
                {"doi": f"https://doi.org/{PUBLISHED}", "is_oa": False},
                {"doi": f"https://doi.org/{PREPRINT}", "is_oa": True,
                 "pdf_url": "https://arxiv.org/pdf/1102.1523", "license": "cc-by"},
            ],
        }

        def lookup(request):
            self.assertEqual(request.url.host, "api.openalex.org")
            self.assertIn(request.url.raw_path.split(b"?")[0], (
                b"/works/doi:10.48550%2Farxiv.1102.1523", b"/works/doi:10.1109%2Fmcse.2011.37",
                b"/works/doi:10.3390%2Fagronomy15020379",
            ))
            return httpx.Response(200, json=canonical)

        async with httpx.AsyncClient(transport=httpx.MockTransport(lookup)) as client:
            preprint, = await fetcher._openalex_doi(client, PREPRINT, 1)
            published, = await fetcher._openalex_doi(client, PUBLISHED, 1)
            unrelated = await fetcher._openalex_doi(client, DOI, 1)
        self.assertEqual((preprint["doi"], preprint["pdf_url"], preprint["license"]),
                         (PREPRINT, "https://arxiv.org/pdf/1102.1523", "cc-by"))
        self.assertEqual((preprint["abstract"], preprint["year"]), ("", None))
        self.assertEqual((published["doi"], published["pdf_url"], published["license"]),
                         (PUBLISHED, None, None))
        self.assertEqual(published["abstract"], "Publisher-only abstract")
        self.assertEqual(unrelated, [])

    async def test_exact_match_is_prioritized_and_keeps_keyword_results(self):
        async def broad(client, question, limit):
            return [record("Nearby study", "10.3390/nearby")]

        async def exact(client, doi, limit):
            if doi == DOI:
                return [record("Named maize experiment", DOI)]
            raise httpx.ReadTimeout("offline provider detail")

        with (
            patch.object(fetcher, "ADAPTERS", (("OpenAlex", broad), ("CORE", broad))),
            patch.object(fetcher, "_openalex_doi", exact),
            patch.object(fetcher, "_crossref_doi", AsyncMock(return_value=[])),
        ):
            papers, reports = await fetcher.search_papers(["generic maize"],
                                                        requested_dois=(DOI, PUBLISHED))
        self.assertEqual([p["doi"] for p in papers], [DOI, "10.3390/nearby"])
        first = reports[0]
        self.assertEqual((first["source"], first["state"]), ("OpenAlex", "partial"))
        self.assertEqual([item["query"] for item in first["queries"]], ["generic maize", DOI, PUBLISHED])
        self.assertIn("matched 1/2", first["detail"])

    async def test_explicit_lookup_survives_model_query_expansion(self):
        search = AsyncMock(return_value=([], []))
        question = f"Does the experiment in {DOI} test the exact irrigation volume?"
        expanded = ["generic work", "alternate work"]
        with (
            patch.dict(os.environ, {"LIVE_PAPER_LIMIT": ""}),
            patch.object(pipeline, "_queries", AsyncMock(return_value=(expanded, "test expansion"))),
            patch.object(pipeline, "search_papers", search),
        ):
            response = await pipeline.analyze(question, "research")
        self.assertEqual(response.hypothesis, question)
        search.assert_awaited_once_with(expanded, limit=pipeline.DEFAULT_PAPER_LIMIT, requested_dois=(DOI,))

    def test_an_exact_published_doi_uses_its_own_full_text_fields(self):
        rows = [
            {**record("Same title", PREPRINT, pdf_url="https://arxiv.org/pdf/1102.1523",
                      abstract="Separate preprint text."), "rank": 1, "source": "arXiv", "matched_query": "q"},
            {**record("Same title", PUBLISHED, abstract="Publisher text."),
             "rank": 4, "source": "OpenAlex", "matched_query": PUBLISHED},
        ]
        published, = fetcher.deduplicate(rows, 2, requested_dois=(PUBLISHED,))
        self.assertEqual(published["sources"], ["arXiv", "OpenAlex"])
        self.assertEqual((published["abstract"], published["pdf_urls"]), ("Publisher text.", []))
        papers = fetcher.deduplicate(rows, 2, requested_dois=(PREPRINT,))
        self.assertEqual([p["doi"] for p in papers], [PREPRINT, PUBLISHED])

    def test_only_a_matching_explicit_work_can_replace_a_caption_with_measured_yield(self):
        question = f"In {DOI}, did 75% of full drip irrigation maintain maize grain yield at equal salinity?"
        context = "The researchers recorded crop response in a replicated field design."
        caption = "Figure 11 illustrates the effect of varying irrigation water quantity and quality on maize yield."
        result = "While deficit irrigation (W1) resulted in a 4.20–8.14% reduction in yield compared to full irrigation (W2)"
        pages = [{"page": 1, "locator": "PDF page 1", "text": context},
                 {"page": 13, "locator": "PDF page 13", "text": f"{caption} {result}."}]
        excerpts = [
            {"excerpt_id": 1, "locator": "PDF page 1", "quote": context},
            {"excerpt_id": 2, "locator": "PDF page 1", "quote": context},
            {"excerpt_id": 3, "locator": "PDF page 13", "quote": caption},
        ]
        source = {"paper_id": "maize-paper", "doi": DOI, "pages": pages, "sources": ["OpenAlex"],
                  "pdf_url": "https://example.org/maize.pdf"}
        revised = pipeline._prefer_requested_outcome(source, question, pages, excerpts)
        self.assertEqual(revised, [*excerpts[:2], {**excerpts[2], "quote": result}])
        self.assertEqual(pipeline.cite_quote(source, result, revised[2]["locator"]).url,
                         "https://example.org/maize.pdf#page=13")
        near_paper = {**source, "doi": PUBLISHED}
        self.assertIs(pipeline._prefer_requested_outcome(near_paper, question, pages, excerpts), excerpts)
        ambiguous = question.replace("maize grain yield", "maize grain yield or water productivity")
        self.assertIs(pipeline._prefer_requested_outcome(source, ambiguous, pages, excerpts), excerpts)
        wrong_baseline = [{**p, "text": p["text"].replace("compared to full irrigation (W2)",
                           "compared to alternate plots against full irrigation.")} for p in pages]
        self.assertIs(pipeline._prefer_requested_outcome({**source, "pages": wrong_baseline},
                                                         question, wrong_baseline, excerpts), excerpts)


if __name__ == "__main__":
    unittest.main()
