from hashlib import sha256
import unittest
from unittest.mock import AsyncMock, patch

from pydantic import ValidationError

from backend.cals_cells import read_cals_table
from backend.publisher_catalog import PUBLISHER_TABLES
from backend.publisher_table import publisher_table_intent, resolve_publisher_claim
from backend.schemas import TableMeasurement


KEY = "amt-beijing-table-3"
DOI = "10.5194/amt-18-4871-2025"
BIAS = (
    f"For DOI {DOI}, was the mean CO₂ bias itself below 1.0 ppm for the environment- and drift-corrected "
    "SENSE-IAP readings against Picarro at Beijing-IAP? Use the 24 h running-mean evaluation."
)
SIGNED = (
    f"In the 24 h running-mean evaluation in DOI {DOI}, was the mean CO₂ bias for the manufacturer’s "
    "SenseAir-Corrected readings against Picarro at Beijing-IAP below −3.0 ppm? Use the reported mean and keep its sign."
)
BODY_HEADER = ("Sensors", "RMSE", "Bias", "RMSE", "Bias", "RMSE", "Bias", "RMSE", "Bias")


def row(values):
    return "<o:row>" + "".join(f'<o:entry colname="c{i}">{value}</o:entry>' for i, value in enumerate(values, 1)) + "</o:row>"


def fixture():
    columns = "".join(f'<o:colspec colnum="{i}" colname="c{i}"/>' for i in range(1, 10))
    return f"""
<article xmlns:o="http://docs.oasis-open.org/ns/oasis-exchange/table">
  <front><article-meta><article-id pub-id-type="doi">{DOI}</article-id></article-meta></front>
  <body><table-wrap id="T3"><label>Table 3</label>
  <caption><p>Evaluation parameters of the CO2 concentration compared to those from Picarro at the Beijing-IAP (unit: ppm).</p></caption>
  <o:table><o:tgroup cols="9">{columns}
    <o:thead><o:row>
      <o:entry colname="c1">Data type</o:entry><o:entry namest="c2" nameend="c3">SenseAir-Corrected</o:entry>
      <o:entry namest="c4" nameend="c5">Raw signal</o:entry><o:entry namest="c6" nameend="c7">SENSE-IAP-Env-Corrected</o:entry>
      <o:entry namest="c8" nameend="c9">SENSE-IAP-Env + Drift-Corrected</o:entry>
    </o:row></o:thead>
    <o:tbody>{row(BODY_HEADER)}{row(('Mean', '12.1', '−3.3', '38.2', '−21.1', '15.8', '−12.0', '2.4', '0.8'))}
      {row(('SD', '2.0', '1.4', '9.5', '−5.1', '5.4', '6.2', '0.2', '0.4'))}</o:tbody>
  </o:tgroup></o:table><table-wrap-foot><p>* According to the statistical results of 24 h running means.</p></table-wrap-foot>
  </table-wrap></body>
</article>""".encode()


def pinned(xml):
    return patch.dict(PUBLISHER_TABLES, {KEY: {**PUBLISHER_TABLES[KEY], "xml_sha256": sha256(xml).hexdigest()}})


class PublisherAmtTableTest(unittest.IsolatedAsyncioTestCase):
    async def test_selects_matching_mean_and_spread_by_full_column(self):
        xml = fixture()
        with pinned(xml), patch("backend.publisher_table._fetch_table_xml", AsyncMock(return_value=xml)):
            for query, value, sd, stance, column in (
                (BIAS, "0.8", "0.4", "SUPPORTS", "SENSE-IAP-Env + Drift-Corrected › Bias"),
                (BIAS.replace("bias", "RMSE"), "2.4", "0.2", "REFUTES", "SENSE-IAP-Env + Drift-Corrected › RMSE"),
                (SIGNED, "-3.3", "1.4", "SUPPORTS", "SenseAir-Corrected › Bias"),
            ):
                with self.subTest(query=query):
                    self.assertEqual(publisher_table_intent(query), KEY)
                    result = await resolve_publisher_claim(KEY, query)
                    self.assertEqual((result.state, result.stance), ("verified", stance))
                    measurement = result.measurement
                    self.assertEqual((measurement.row_value, measurement.column_header), ("Mean", column))
                    self.assertEqual((measurement.value, measurement.standard_deviation), (value, sd))
                    self.assertNotIn("ci95_half_width", measurement.model_dump())
                    for changes in ({"standard_deviation": None}, {"ci95_half_width": sd}, {"standard_deviation": "-0.4"}):
                        with self.assertRaises(ValidationError):
                            TableMeasurement.model_validate({**measurement.model_dump(), **changes})

    async def test_disallows_unverified_scope_or_spread(self):
        with patch("backend.publisher_table._fetch_table_xml", AsyncMock()) as fetch:
            for query in (
                BIAS.split("?", 1)[0] + "?", BIAS.replace("24 h", "12 h"),
                BIAS.replace("Beijing-IAP", "another site"), BIAS.replace("against Picarro", "against another reference"),
                BIAS.replace("mean", "standard deviation", 1), BIAS.replace(" ppm ", " ppb "),
                BIAS.replace("environment- and drift-corrected SENSE-IAP", "raw"),
                BIAS.replace("evaluation.", "evaluation in summer."),
            ):
                with self.subTest(query=query):
                    self.assertEqual(publisher_table_intent(query), KEY)
                    result = await resolve_publisher_claim(KEY, query)
                    self.assertEqual((result.state, result.measurement), ("unresolved", None))
            fetch.assert_not_awaited()
        xml = fixture().replace(b">0.4</o:entry>", b">-0.4</o:entry>")
        with pinned(xml), patch("backend.publisher_table._fetch_table_xml", AsyncMock(return_value=xml)):
            result = await resolve_publisher_claim(KEY, BIAS)
        self.assertEqual((result.state, result.measurement), ("unresolved", None))

    async def test_requires_pinned_source_verified_footnote_and_registered_body_header(self):
        xml = fixture()
        self.assertIsNone(read_cals_table(xml, DOI, "T3"))
        with pinned(xml), patch("backend.publisher_table._fetch_table_xml", AsyncMock(return_value=xml + b"\n")):
            self.assertEqual((await resolve_publisher_claim(KEY, BIAS)).state, "unavailable")
        for changed in (xml.replace(b"24 h", b"12 h"), xml.replace(b">Sensors</o:entry>", b">Sensor</o:entry>")):
            with pinned(changed), patch("backend.publisher_table._fetch_table_xml", AsyncMock(return_value=changed)):
                self.assertEqual((await resolve_publisher_claim(KEY, BIAS)).state, "unavailable")
        table = read_cals_table(xml, DOI, "T3", first_body_header=BODY_HEADER)
        mean = table.cell("Mean", ("SENSE-IAP-Env + Drift-Corrected", "Bias"))
        self.assertEqual((mean.row, mean.column), (2, 9))
