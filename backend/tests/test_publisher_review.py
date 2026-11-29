import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from backend import main
from backend.publisher_catalog import PUBLISHER_TABLES


CATALOG = PUBLISHER_TABLES["wes-lg-table-5"]
DOI = CATALOG["doi"]
QUERY = (
    f"According to {DOI}, in Table 5 at LG, was the point estimate of the with-PE "
    "wind speed bias at 62 m below −0.075 m/s?"
)
XML = f"""<article xmlns:o="http://docs.oasis-open.org/ns/oasis-exchange/table">
<front><article-meta><article-id pub-id-type="doi">{DOI}</article-id></article-meta></front>
<body><table-wrap id="T5"><label>Table 5</label>
<caption><p>Wind speed bias and the 95 % confidence interval at the LG lidar location.</p></caption>
<o:table><o:tgroup cols="3">
<o:colspec colname="a" colnum="1"/><o:colspec colname="b" colnum="2"/><o:colspec colname="c" colnum="3"/>
<o:thead>
<o:row><o:entry colname="a"/><o:entry namest="b" nameend="c">Wind speed bias [m s−1]</o:entry></o:row>
<o:row><o:entry colname="a">Altitude [m]</o:entry><o:entry colname="b">Without PE</o:entry>
<o:entry colname="c">With PE</o:entry></o:row>
</o:thead><o:tbody><o:row><o:entry colname="a">62</o:entry><o:entry colname="b">−0.08±0.04</o:entry>
<o:entry colname="c">−0.07±0.04</o:entry></o:row></o:tbody>
</o:tgroup></o:table></table-wrap></body></article>""".encode("utf-8")


class PublisherReviewHttpTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(main, "CACHE", cache))
        self.fetch = self.enterContext(patch("backend.publisher_table._fetch_table_xml", AsyncMock(return_value=XML)))
        self.general_search = self.enterContext(patch("backend.pipeline.search_papers", AsyncMock()))
        self.model = self.enterContext(patch("backend.pipeline.json_response", AsyncMock()))

    async def asyncSetUp(self):
        await self.enterAsyncContext(main.app.router.lifespan_context(main.app))
        self.connection = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://testserver",
        ))

    async def job_result(self, hypothesis, job_id):
        url = f"/api/analysis-jobs/{job_id}"
        start = await self.connection.put(url, json={"hypothesis": hypothesis, "domain": "Earth and environmental science"})
        self.assertEqual(start.status_code, 202, start.text)
        async with asyncio.timeout(3):
            while True:
                snapshot = (await self.connection.get(url)).json()
                if snapshot["status"] == "completed":
                    break
                self.assertNotIn(snapshot["status"], {"failed", "canceled"}, snapshot)
                await asyncio.sleep(0.01)
        response = await self.connection.get(f"{url}/result")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_signed_verdict_and_citation_survive_cache_and_synthesis(self):
        result = await self.job_result(QUERY, "a" * 32)
        row, = result["synthesis_matrix"]
        self.assertEqual(row["status"], "SINGLE_STUDY")
        evidence, = row["evidence"]
        self.assertEqual(evidence["stance"], "REFUTES")
        self.assertEqual(evidence["url"], CATALOG["url"])
        self.assertEqual(evidence["locator"], "Table 5")
        self.assertEqual(evidence["quote"], "")
        self.assertFalse(evidence["verified"])
        measurement = evidence["table_measurement"]
        self.assertEqual(measurement["publisher_table"], "wes-lg-table-5")
        self.assertEqual((measurement["value"].replace("−", "-"), measurement["unit"], measurement["ci95_half_width"]),
                         ("-0.07", "m/s", "0.04"))
        self.assertEqual(result["papers"][0]["findings"][0]["evidence"], evidence)
        refresh = await self.connection.post("/api/synthesize", json={"query_id": result["query_id"], "figure_audits": []})
        self.assertEqual(refresh.status_code, 200, refresh.text)
        self.assertEqual(refresh.json(), result)
        self.fetch.assert_awaited_once()
        self.general_search.assert_not_awaited()
        self.model.assert_not_awaited()

    async def test_absent_row_keeps_scientific_and_ui_state_unresolved(self):
        result = await self.job_result(QUERY.replace("62 m", "63 m"), "b" * 32)
        row, = result["synthesis_matrix"]
        self.assertEqual((row["status"], row["evidence"], result["stats"]["papers_analyzed"]), ("UNTESTED", [], 0))
        self.assertEqual(result["papers"][0]["findings"], [])
        self.fetch.assert_awaited_once()
        self.general_search.assert_not_awaited()
        self.model.assert_not_awaited()

    async def test_old_saved_direction_requires_a_new_scoped_search(self):
        legacy = main.load_preset("quantization").model_copy(update={
            "mode": "live", "query_id": "c" * 32, "hypothesis": QUERY,
        })
        main.save(legacy)
        response = await self.connection.post("/api/synthesize", json={"query_id": legacy.query_id, "figure_audits": []})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        row, = result["synthesis_matrix"]
        self.assertEqual((row["status"], row["evidence"], result["premortem_risks"]), ("UNTESTED", [], []))
        self.assertEqual(result["papers"][0]["doi"], DOI)
        self.assertIn("new search", row["consensus_summary"])
        self.fetch.assert_not_awaited()
        self.model.assert_not_awaited()
