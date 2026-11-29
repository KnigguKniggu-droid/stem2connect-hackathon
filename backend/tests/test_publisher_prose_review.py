from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from backend import main
from backend.publisher_prose_review import WES
from backend.tests.test_analysis_jobs import await_status, client, job_url


QUERY = (
    f"In DOI {WES.doi}, is the reported average RMSE of wake centre tracking "
    "below 0.06 rotor diameters at 3% ambient turbulence intensity?"
)
XML = f"""<article>
<front><article-meta><article-id pub-id-type="doi">{WES.doi}</article-id></article-meta></front>
<body><sec id="Ch1.S4"><title>Discussion</title>
<sec id="Ch1.S4.SS4"><title>Current limitations</title>
<p>Similarly, turbine yaw offsets are also not considered in this work.</p></sec></sec>
<sec id="Ch1.S5"><title>Conclusions</title><p>
Wake centre tracking reports an average RMSE of 0.085 and 0.044 D for Iamb of 9 % and 3 %, respectively;
and wake lateral border tracking reports an average RMSE of 0.11 and 0.075 D for Iamb of 9 % and 3 %, respectively.
</p></sec></body></article>""".encode("utf-8")


class PublisherProseHttpTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(main, "CACHE", cache))
        self.fetch = self.enterContext(patch("backend.publisher_prose_review._fetch_table_xml", AsyncMock(return_value=XML)))
        self.general_models = self.enterContext(patch("backend.pipeline.json_response", AsyncMock()))

    async def asyncSetUp(self):
        await self.enterAsyncContext(main.app.router.lifespan_context(main.app))
        self.connection = await self.enterAsyncContext(client())

    async def job(self, hypothesis, identifier="a" * 32):
        url = job_url(identifier)
        start = await self.connection.put(url, json={"hypothesis": hypothesis, "domain": "Earth and environmental science"})
        self.assertEqual(start.status_code, 202, start.text)
        await await_status(self.connection, "completed", identifier)
        response = await self.connection.get(f"{url}/result")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_verified_quote_and_comparison_stay_bound_through_refresh(self):
        result = await self.job(QUERY)
        row, = result["synthesis_matrix"]
        evidence, = row["evidence"]
        self.assertEqual((row["status"], evidence["stance"], evidence["verified"]), ("SINGLE_STUDY", "SUPPORTS", True))
        self.assertIn("0.044", row["consensus_summary"])
        self.assertIn("respectively", evidence["quote"])
        self.assertEqual(evidence["url"], WES.article + "#Ch1.S5")
        self.assertEqual(result["papers"][0]["findings"][0]["evidence"], evidence)
        refreshed = await self.connection.post("/api/synthesize", json={"query_id": result["query_id"], "figure_audits": []})
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        self.assertEqual(refreshed.json(), result)
        self.fetch.assert_awaited_once_with(WES.xml)
        self.general_models.assert_not_awaited()

    async def test_extra_yaw_condition_remains_unresolved_through_refresh(self):
        result = await self.job(QUERY.rstrip("?") + " and a 10-degree turbine yaw offset?")
        row, = result["synthesis_matrix"]
        self.assertEqual(row["status"], "UNTESTED")
        self.assertFalse(any(item["stance"] in {"SUPPORTS", "REFUTES"} for item in row["evidence"]))
        self.assertEqual(result["papers"][0]["findings"], [])
        refreshed = await self.connection.post("/api/synthesize", json={"query_id": result["query_id"], "figure_audits": []})
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        self.assertEqual(refreshed.json(), result)
        self.general_models.assert_not_awaited()

    async def test_wrong_article_doi_cannot_yield_a_direction(self):
        self.fetch.return_value = XML.replace(WES.doi.encode(), b"10.5194/wes-99-999-2025")
        result = await self.job(QUERY)
        row, = result["synthesis_matrix"]
        self.assertEqual((row["status"], row["evidence"]), ("UNTESTED", []))
        self.assertEqual(result["source_reports"][0]["state"], "unavailable")
        self.general_models.assert_not_awaited()

    async def test_legacy_unscoped_result_cannot_reopen_as_a_verdict(self):
        legacy = main.load_preset("quantization").model_copy(update={
            "mode": "live", "query_id": "c" * 32, "hypothesis": QUERY,
        })
        main.save(legacy)
        refreshed = await self.connection.post("/api/synthesize", json={"query_id": legacy.query_id, "figure_audits": []})
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        row, = refreshed.json()["synthesis_matrix"]
        self.assertEqual((row["status"], row["evidence"]), ("UNTESTED", []))
        self.assertIn("new search", row["consensus_summary"])
        self.fetch.assert_not_awaited()
        self.general_models.assert_not_awaited()
