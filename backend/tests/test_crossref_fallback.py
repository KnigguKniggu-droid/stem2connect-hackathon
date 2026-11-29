import asyncio
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import httpx

from backend import fetcher


DOI = "10.1000/exact.123"
SECOND_DOI = "10.1000/exact.456"
TITLE = "The requested bridge experiment"


def deposit(doi=DOI, title=None):
    return {"message": {
        "DOI": doi,
        "title": [TITLE] if title is None else title,
        "abstract": "<jats:p>The bridge was exposed to a single load.</jats:p>",
        "URL": "https://www.example.com/unrelated",
        "link": [{"URL": "https://www.example.com/file.pdf", "content-type": "application/pdf"}],
    }}


class CrossrefFallbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        cooldown = patch.object(fetcher, "_crossref_retry_at", 0.0, create=True)
        cooldown.start()
        self.addCleanup(cooldown.stop)

    @contextmanager
    def providers(self, crossref, direct=(), ordinary=()):
        async def no_openalex_hits(*args):
            return []

        async def broad(*args):
            return list(ordinary)

        async def exact(client, doi, limit):
            return [record for record in direct if record["doi"] == doi]

        async def handle(request):
            self.assertEqual(request.url.host, "api.crossref.org")
            self.calls.append(request)
            result = crossref(request)
            return await result if asyncio.iscoroutine(result) else result

        self.calls = []
        client = httpx.AsyncClient
        transport = httpx.MockTransport(handle)
        with (
            patch.object(fetcher, "ADAPTERS", (("OpenAlex", no_openalex_hits), ("CORE", broad))),
            patch.object(fetcher, "_openalex_doi", exact),
            patch.object(fetcher.httpx, "AsyncClient", side_effect=lambda **kwargs: client(transport=transport, **kwargs)),
        ):
            yield

    async def test_missing_explicit_work_uses_exact_crossref_metadata_only(self):
        with self.providers(lambda request: httpx.Response(200, json=deposit(doi=DOI.upper()))):
            papers, reports = await fetcher.search_papers(["bridge load"], requested_dois=(DOI,))

        request, = self.calls
        self.assertEqual(request.url.raw_path, b"/works/10.1000%2Fexact.123")
        self.assertEqual(request.extensions["timeout"]["read"], 3)
        paper, = papers
        self.assertEqual((paper["title"], paper["doi"], paper["sources"]), (TITLE, DOI, ["Crossref"]))
        self.assertEqual(paper["url"], f"https://doi.org/{DOI}")
        self.assertEqual(paper["abstract"], "The bridge was exposed to a single load.")
        self.assertEqual(paper["pdf_urls"], [])
        self.assertIsNone(paper["source_provenance"][0]["pdf_url"])
        self.assertEqual(reports[-1]["source"], "Crossref")
        self.assertEqual(reports[-1]["queries"], [{"query": DOI, "state": "ok", "count": 1}])

    async def test_fallback_caps_lookups_and_keeps_concrete_statuses(self):
        def respond(request):
            if request.url.path.endswith(DOI):
                return httpx.Response(404)
            return httpx.Response(200, json=deposit(SECOND_DOI))

        with self.providers(respond):
            papers, reports = await fetcher.search_papers([], requested_dois=(DOI, SECOND_DOI, "10.1000/exact.789"))

        self.assertEqual([paper["doi"] for paper in papers], [SECOND_DOI])
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(reports[-1]["queries"], [
            {"query": DOI, "state": "no_results", "count": 0},
            {"query": SECOND_DOI, "state": "ok", "count": 1},
        ])

    async def test_successful_index_resolution_and_keyword_queries_skip_crossref(self):
        exact = fetcher._record(TITLE, doi=DOI)
        for direct, ordinary, requested in (([exact], [], (DOI,)), ([], [exact], (DOI,)), ([], [], ())):
            with self.subTest(direct=direct, ordinary=ordinary, requested=requested):
                with self.providers(self.fail, direct, ordinary):
                    _, reports = await fetcher.search_papers(["bridge load"], requested_dois=requested)
                self.assertEqual(self.calls, [])
                self.assertNotIn("Crossref", [report["source"] for report in reports])

    async def test_missing_mismatch_malformed_title_and_timeout_do_not_supply_a_paper(self):
        def timeout(request):
            raise httpx.ReadTimeout("simulated timeout", request=request)

        cases = (
            (lambda _: httpx.Response(404), "no_results", "0 records"),
            (lambda _: httpx.Response(200, json=deposit(SECOND_DOI)), "unavailable", "unrecognized"),
            (lambda _: httpx.Response(200, json=deposit(doi=None)), "unavailable", "unrecognized"),
            (lambda _: httpx.Response(200, json=deposit(title=["<em>…</em>"])), "unavailable", "unrecognized"),
            (lambda _: httpx.Response(200, json=deposit(title=TITLE)), "unavailable", "unrecognized"),
            (timeout, "unavailable", "timed out"),
        )
        for respond, state, detail in cases:
            with self.subTest(state=state, detail=detail):
                with self.providers(respond):
                    papers, reports = await fetcher.search_papers(["bridge load"], requested_dois=(DOI,))
                self.assertEqual(len(self.calls), 1)
                self.assertEqual(papers, [])
                self.assertEqual((reports[-1]["source"], reports[-1]["state"]), ("Crossref", state))
                self.assertIn(detail, reports[-1]["detail"])

    async def test_fallback_cancels_even_a_transport_that_ignores_http_timeouts(self):
        async def stalled_response(request):
            await asyncio.Event().wait()

        with self.providers(stalled_response), patch.object(fetcher, "CROSSREF_REQUEST_SECONDS", 0.02):
            papers, reports = await asyncio.wait_for(fetcher.search_papers([], requested_dois=(DOI,)), timeout=1)

        self.assertEqual(len(self.calls), 1)
        self.assertEqual(papers, [])
        self.assertEqual(reports[-1]["queries"], [{"query": DOI, "state": "unavailable", "count": 0}])
        self.assertIn("timed out", reports[-1]["detail"])

    async def test_rate_limit_reports_only_the_attempt_and_avoids_an_immediate_retry(self):
        with self.providers(lambda _: httpx.Response(429, headers={"Retry-After": "60"})):
            papers, reports = await fetcher.search_papers(["bridge load"], requested_dois=(DOI, SECOND_DOI))
            _, next_reports = await fetcher.search_papers(["bridge load"], requested_dois=(DOI,))

        self.assertEqual(len(self.calls), 1)
        self.assertEqual(papers, [])
        self.assertEqual(reports[-1]["state"], "rate_limited")
        self.assertEqual(reports[-1]["queries"], [{"query": DOI, "state": "rate_limited", "count": 0}])
        self.assertNotIn("Crossref", [report["source"] for report in next_reports])

    async def test_concurrent_search_does_not_claim_an_unattempted_lookup(self):
        started, finish = asyncio.Event(), asyncio.Event()

        async def blocked_response(request):
            started.set()
            await finish.wait()
            return httpx.Response(200, json=deposit())

        with self.providers(blocked_response):
            active = asyncio.create_task(fetcher.search_papers([], requested_dois=(DOI,)))
            try:
                await asyncio.wait_for(started.wait(), timeout=1.5)
                missing, reports = await fetcher.search_papers([], requested_dois=(SECOND_DOI,))
                self.assertEqual(missing, [])
                self.assertNotIn("Crossref", [report["source"] for report in reports])
            finally:
                finish.set()
                await active

        self.assertEqual(len(self.calls), 1)
