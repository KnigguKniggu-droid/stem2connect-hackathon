import asyncio
from datetime import datetime, timezone
from email.utils import format_datetime
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

from backend import fetcher


class ProviderAdmissionTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(fetcher, "semantic_pacer", fetcher._Pacer(0)))
        self.enterContext(patch.object(fetcher, "_PROVIDER_GATES", {
            "Semantic Scholar": fetcher._ProviderGate(single_request=True), "CORE": fetcher._ProviderGate(),
        }))

    async def test_retry_after_numeric_and_http_date_hold_across_new_searches(self):
        now = 1_767_225_600.0
        future = format_datetime(datetime.fromtimestamp(now + 6, timezone.utc), usegmt=True)
        for source, adapter, header, delay in (
            ("Semantic Scholar", fetcher._semantic_scholar, "5", 5),
            ("Semantic Scholar", fetcher._semantic_scholar, future, 6),
            ("CORE", fetcher._core, "5", 5),
        ):
            with self.subTest(source=source, retry_after=header):
                requests = []
                schema = {"results": []} if source == "CORE" else {"data": []}
                clock = SimpleNamespace(monotonic=lambda: point, time=lambda: point)
                point = now

                def reply(request):
                    requests.append(request)
                    if len(requests) == 1:
                        return httpx.Response(429, headers={"Retry-After": header})
                    return httpx.Response(200, json=schema)

                with (
                    patch.object(fetcher, "time", clock),
                    patch.dict(fetcher._PROVIDER_GATES, {source: fetcher._ProviderGate(single_request=source != "CORE")}),
                    patch.object(fetcher, "semantic_pacer", fetcher._Pacer(0)),
                ):
                    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                        _, first = await fetcher._search_provider(client, source, adapter, ["first", "second"], 4)
                        point = now + delay - 0.1
                        _, held = await fetcher._search_provider(client, source, adapter, ["held"], 4)
                        self.assertEqual(len(requests), 1)
                        point = now + delay
                        _, resumed = await fetcher._search_provider(client, source, adapter, ["resumed"], 4)

                self.assertEqual(len(requests), 2)
                self.assertEqual(first["state"], "rate_limited")
                self.assertEqual([item["state"] for item in first["queries"]], ["rate_limited", "deferred"])
                self.assertEqual(held["state"], "deferred")
                self.assertIn("earlier HTTP 429", held["queries"][0]["detail"])
                self.assertEqual(resumed["state"], "no_results")

    async def test_semantic_scholar_inflight_request_does_not_block_or_cancel_siblings(self):
        started, finished = asyncio.Event(), asyncio.Event()
        requests = []

        async def reply(request):
            requests.append(request.url.params["query"])
            started.set()
            await finished.wait()
            return httpx.Response(200, json={"data": [{"title": "Useful result", "paperId": "sample"}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            active = asyncio.create_task(fetcher._search_provider(
                client, "Semantic Scholar", fetcher._semantic_scholar, ["active"], 4,
            ))
            try:
                await asyncio.wait_for(started.wait(), 1)
                empty, busy = await asyncio.wait_for(fetcher._search_provider(
                    client, "Semantic Scholar", fetcher._semantic_scholar, ["defer one", "defer two"], 4,
                ), 0.5)
                self.assertEqual(empty, [])
                self.assertEqual(busy["state"], "deferred")
                self.assertEqual([item["state"] for item in busy["queries"]], ["deferred", "deferred"])
                self.assertIn("still running", busy["queries"][0]["detail"])
            finally:
                finished.set()
                records, first = await active
        self.assertEqual(requests, ["active"])
        self.assertEqual([item["title"] for item in records], ["Useful result"])
        self.assertEqual(first["state"], "ok")

    async def test_cancel_releases_semantic_scholar_admission(self):
        started = asyncio.Event()

        async def reply(request):
            if request.url.params["query"] == "cancel":
                started.set()
                await asyncio.Event().wait()
            return httpx.Response(200, json={"data": []})

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            active = asyncio.create_task(fetcher._search_provider(
                client, "Semantic Scholar", fetcher._semantic_scholar, ["cancel"], 4,
            ))
            await asyncio.wait_for(started.wait(), 1)
            active.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await active
            _, resumed = await fetcher._search_provider(
                client, "Semantic Scholar", fetcher._semantic_scholar, ["resumed"], 4,
            )
        self.assertEqual(resumed["state"], "no_results")

    async def test_core_wall_time_budget_keeps_earlier_record_and_cancels_stall(self):
        ended = asyncio.Event()
        calls = []

        async def reply(request):
            calls.append(request.url.params["q"])
            if calls == ["useful"]:
                return httpx.Response(200, json={"results": [{"title": "Useful CORE record", "id": 42}]})
            try:
                await asyncio.Event().wait()
            finally:
                ended.set()

        with patch.object(fetcher, "CORE_SEARCH_SECONDS", 0.05):
            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                records, report = await asyncio.wait_for(fetcher._search_provider(
                    client, "CORE", fetcher._core, ["useful", "stall"], 4,
                ), 0.8)
        self.assertEqual(calls, ["useful", "stall"])
        self.assertTrue(ended.is_set())
        self.assertEqual([item["title"] for item in records], ["Useful CORE record"])
        self.assertEqual(report["state"], "partial")
        self.assertEqual(report["queries"][1]["detail"], "Provider request timed out")

    async def test_exhausted_core_budget_is_not_reported_as_attempted(self):
        async def unsent(*_):
            self.fail("A request started with no CORE time budget")

        with patch.object(fetcher, "CORE_SEARCH_SECONDS", 0):
            _, report = await fetcher._search_provider(None, "CORE", unsent, ["first", "second"], 4)
        self.assertEqual(report["state"], "deferred")
        self.assertEqual([item["state"] for item in report["queries"]], ["deferred", "deferred"])
        self.assertIn("time budget exhausted", report["detail"])

    async def test_throttled_provider_preserves_sibling_and_exact_doi_records(self):
        doi = "10.1234/explicit"
        calls = []

        async def regular(*_):
            return [fetcher._record("Useful sibling record")]

        async def exact(_client, query, _limit):
            self.assertEqual(query, doi)
            return [fetcher._record("Explicit DOI record", doi=doi)]

        def reply(request):
            calls.append(request)
            self.assertEqual(request.url.host, "api.semanticscholar.org")
            return httpx.Response(429, headers={"Retry-After": "30"})

        client = httpx.AsyncClient
        with (
            patch.object(fetcher.httpx, "AsyncClient", side_effect=lambda **kwargs: client(
                transport=httpx.MockTransport(reply), **kwargs,
            )),
            patch.object(fetcher, "ADAPTERS", (
                ("OpenAlex", regular), ("Semantic Scholar", fetcher._semantic_scholar),
            )),
            patch.object(fetcher, "_openalex_doi", exact),
        ):
            records, reports = await fetcher.search_papers(["first", "second"], requested_dois=(doi,))
        self.assertEqual(len(calls), 1)
        self.assertEqual([item["title"] for item in records], ["Explicit DOI record", "Useful sibling record"])
        self.assertEqual(reports[0]["state"], "ok")
        self.assertEqual(reports[1]["state"], "rate_limited")
        self.assertEqual(reports[1]["queries"][1]["state"], "deferred")
