from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import httpx

from backend import fetcher
from backend.pipeline import _paper
from backend.schemas import SourceReport


ZENO_DOI = "10.5281/zenodo.12819872"
SHARED_DOI = "10.1234/test.1"


class FederatedIndexesTests(IsolatedAsyncioTestCase):
    async def test_openaire_search_merges_by_doi_without_losing_upstream_source(self):
        payload = {"header": {"numFound": 1}, "results": [{
            "id": "fixture::article", "mainTitle": "Measuring rainwater capture", "type": "publication",
            "pids": [{"scheme": "doi", "value": SHARED_DOI}],
            "collectedFrom": [{"key": "fixture::institution", "value": "An institutional repository"}],
        }]}
        get = AsyncMock(return_value=httpx.Response(200, json=payload))
        opening = AsyncMock(return_value=[fetcher._record("Measuring rainwater capture", doi=SHARED_DOI)])
        sources = (("OpenAlex", opening), ("OpenAIRE", fetcher._openaire))
        with (
            patch.object(fetcher, "ADAPTERS", sources),
            patch.object(fetcher, "_get", get),
            patch.dict(fetcher._PROVIDER_GATES, {"OpenAIRE": fetcher._ProviderGate(hourly_limit=60)}),
        ):
            papers, reports = await fetcher.search_papers(["rainwater capture", "rainwater failures"])
        get.assert_awaited_once()
        self.assertEqual(get.await_args.kwargs["params"], {"search": "rainwater capture", "type": "publication", "pageSize": 8})
        paper, = papers
        encoded = _paper(paper, []).model_dump()
        self.assertEqual(encoded["sources"], ["OpenAlex", "OpenAIRE"])
        self.assertNotIn("repositories", encoded["source_provenance"][0])
        self.assertEqual(encoded["source_provenance"][1]["repositories"], [
            {"id": "fixture::institution", "name": "An institutional repository"},
        ])
        self.assertEqual(reports[1]["state"], "ok")

    async def test_exact_datacite_artifact_is_a_bounded_metadata_fallback(self):
        catalog = AsyncMock(return_value=[])
        exact = AsyncMock(return_value=[fetcher._record(
            "Public reference dataset", doi=ZENO_DOI, repositories=[{"id": "cern.zenodo", "name": "cern.zenodo"}],
        )])
        openaire = AsyncMock(side_effect=AssertionError("An already matched DOI was queried again"))
        with (
            patch.object(fetcher, "ADAPTERS", (("OpenAlex", catalog), ("DataCite", catalog), ("OpenAIRE", catalog))),
            patch.object(fetcher, "_openalex_doi", catalog),
            patch.object(fetcher, "_crossref_fallback", AsyncMock(return_value=([], None))),
            patch.object(fetcher, "_datacite_doi", exact),
            patch.object(fetcher, "_openaire_doi", openaire),
        ):
            papers, reports = await fetcher.search_papers([], requested_dois=(ZENO_DOI,))
        exact.assert_awaited_once()
        self.assertEqual(exact.await_args.args[1:], (ZENO_DOI, 1))
        paper, = papers
        self.assertEqual(paper["doi"], ZENO_DOI)
        self.assertIsNone(paper["pdf_url"])
        self.assertEqual(paper["abstract"], "")
        source = next(report for report in reports if report["source"] == "DataCite")
        self.assertEqual(source["queries"], [{"query": ZENO_DOI, "state": "ok", "count": 1}])


class FederatedCoverageContractTests(TestCase):
    def test_deferred_attempt_reasons_round_trip_and_legacy_values_stay_unchanged(self):
        query = {"query": "rainwater", "state": "deferred", "count": 0, "detail": "Provider cooldown"}
        report = SourceReport.model_validate({"source": "CORE", "state": "deferred", "queries": [query]})
        self.assertEqual(report.model_dump()["queries"], [query])
        query.pop("detail")
        report = SourceReport.model_validate({"source": "CORE", "state": "deferred", "queries": [query]})
        self.assertEqual(report.model_dump()["queries"], [query])

    def test_public_quota_defers_without_sending_and_releases_after_one_hour(self):
        gate = fetcher._ProviderGate(hourly_limit=1)
        with patch.object(fetcher.time, "monotonic", return_value=100):
            with gate.attempt():
                pass
            with self.assertRaisesRegex(fetcher._ProviderDeferred, "hourly request budget"):
                with gate.attempt():
                    self.fail("Sent after exhausting hourly quota")
        with patch.object(fetcher.time, "monotonic", return_value=3701), gate.attempt():
            pass
