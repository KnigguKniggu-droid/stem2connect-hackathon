import unittest
from unittest.mock import AsyncMock, patch

from backend.publisher_table import publisher_table_intent, resolve_publisher_claim


LG_KEY = "wes-lg-table-5"
LG_DOI = "10.5194/wes-11-3273-2026"
LG_QUESTION = (
    f"According to {LG_DOI}, in Table 5 at LG, was the point estimate "
    "of the with-PE wind speed bias at 62 m below −0.075 m/s?"
)
LG_XML = f"""
<article xmlns:o="http://docs.oasis-open.org/ns/oasis-exchange/table" xmlns:m="http://www.w3.org/1998/Math/MathML">
  <front><article-meta><article-id pub-id-type="doi">{LG_DOI}</article-id></article-meta></front>
  <body><table-wrap id="T5"><label>Table 5</label>
    <caption><p>Bias and its 95 % confidence interval at the LG lidar location.</p></caption>
    <o:table><o:tgroup cols="3">
      <o:colspec colname="height" colnum="1"/><o:colspec colname="with" colnum="2"/>
      <o:colspec colname="without" colnum="3"/>
      <o:thead>
        <o:row><o:entry colname="height"/><o:entry namest="with" nameend="without">Wind speed bias [m s−1]</o:entry></o:row>
        <o:row><o:entry colname="height">Altitude [m]</o:entry><o:entry colname="with">With PE</o:entry><o:entry colname="without">Without PE</o:entry></o:row>
      </o:thead>
      <o:tbody><o:row><o:entry colname="height">62</o:entry><o:entry colname="with"><m:math><m:mrow><m:mo>−</m:mo><m:mn>0.07</m:mn><m:mo>±</m:mo><m:mn>0.04</m:mn></m:mrow></m:math></o:entry><o:entry colname="without">−0.08 ± 0.04</o:entry></o:row></o:tbody>
    </o:tgroup></o:table>
  </table-wrap></body>
</article>
""".encode()


class PublisherTableTest(unittest.IsolatedAsyncioTestCase):
    async def test_signed_decimal_and_effect_of_adjacent_condition(self):
        reviewed = []
        with patch("backend.publisher_table._fetch_table_xml", AsyncMock(return_value=LG_XML)) as fetch:
            with_pe = await resolve_publisher_claim(LG_KEY, LG_QUESTION, on_review=lambda: reviewed.append(True))
            without_pe = await resolve_publisher_claim(LG_KEY, LG_QUESTION.replace("with-PE", "without-PE"))
            equality = await resolve_publisher_claim(LG_KEY, LG_QUESTION.replace("below −0.075", "at most −0.07"))
        self.assertEqual(reviewed, [True])
        self.assertEqual(fetch.await_count, 3)
        self.assertEqual(with_pe.state, "verified")
        self.assertEqual(with_pe.stance, "REFUTES")
        self.assertEqual(with_pe.measurement.value, "-0.07")
        self.assertEqual(with_pe.measurement.ci95_half_width, "0.04")
        self.assertEqual(without_pe.stance, "SUPPORTS")
        self.assertEqual(without_pe.measurement.value, "-0.08")
        self.assertEqual(equality.stance, "SUPPORTS")

    async def test_open_result_for_missing_row_and_unsupported_claims(self):
        unsupported = (
            LG_QUESTION.replace("point estimate", "lower confidence limit"),
            LG_QUESTION.replace("62 m", "62 ft"),
            LG_QUESTION.replace("m/s", "degrees"),
            LG_QUESTION.replace("62 m", "62 m or 63 m"),
            LG_QUESTION.replace("−0.075 m/s", "−0.075 to −0.07 m/s"),
        )
        with patch("backend.publisher_table._fetch_table_xml", AsyncMock(return_value=LG_XML)) as fetch:
            for query in unsupported:
                with self.subTest(query=query):
                    self.assertEqual(publisher_table_intent(query), LG_KEY)
                    result = await resolve_publisher_claim(LG_KEY, query)
                    self.assertEqual((result.state, result.measurement), ("unresolved", None))
            fetch.assert_not_awaited()
            missing = await resolve_publisher_claim(LG_KEY, LG_QUESTION.replace("62 m", "63 m"))
            self.assertEqual((missing.state, missing.measurement), ("unresolved", None))
            fetch.assert_awaited_once()

    async def test_reject_mismatched_identity_or_ambiguous_layout(self):
        cases = (
            LG_XML.replace(LG_DOI.encode(), b"10.5194/wes-9-495-2024"),
            LG_XML.replace(b"<label>Table 5</label>", b"<label>Table 4</label>"),
            LG_XML.replace(b'namest="with"', b'namest="height"'),
            b'<!DOCTYPE article [<!ENTITY local "fabricated">]>\n' + LG_XML.replace(b"Bias and its", b"&local;"),
        )
        for xml in cases:
            with self.subTest(xml=xml[:70]), patch("backend.publisher_table._fetch_table_xml", AsyncMock(return_value=xml)):
                result = await resolve_publisher_claim(LG_KEY, LG_QUESTION)
                self.assertEqual((result.state, result.measurement), ("unavailable", None))

    def test_route_requires_supported_doi_and_explicit_table(self):
        self.assertEqual(publisher_table_intent(LG_QUESTION), LG_KEY)
        self.assertEqual(publisher_table_intent(LG_QUESTION.replace(LG_DOI, "https://doi.org/" + LG_DOI)), LG_KEY)
        self.assertIsNone(publisher_table_intent(LG_QUESTION.replace("Table 5", "Table 6")))
        self.assertIsNone(publisher_table_intent(LG_QUESTION.replace(LG_DOI, "10.5194/wes-9-495-2024")))
