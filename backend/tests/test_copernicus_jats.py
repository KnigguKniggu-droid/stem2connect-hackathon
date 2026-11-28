import unittest
from unittest.mock import patch

from backend import parser
from backend.pipeline import cite_quote


DOI = "10.5194/hess-24-987-2020"
ARTICLE = "https://hess.copernicus.org/articles/24/987/2020/"
XML = ARTICLE + "hess-24-987-2020.xml"
PDF = ARTICLE + "hess-24-987-2020.pdf"
EXCERPT = "The median signal remained above the detection threshold across all calibrated observations."
BODY = f"""<body><sec id="Ch1.S3.SS1"><title>Calibrated observations</title>
  <p>{EXCERPT}</p>
  <table-wrap id="T5"><label>Table 5</label>
    <caption><p>Measured signals from different instrument setups.</p></caption>
    <o:table><o:tgroup><o:tbody>
      <o:row><o:entry>Instrument</o:entry><o:entry>Error (mm)</o:entry></o:row>
      <o:row><o:entry>Raw radar</o:entry><o:entry>4.32</o:entry></o:row>
      <o:row><o:entry>Gauge-adjusted radar</o:entry><o:entry>0.76</o:entry></o:row>
    </o:tbody></o:tgroup></o:table>
  </table-wrap>
</sec></body>"""


def article(doi=DOI, body=BODY):
    return f"""<article xmlns:o="http://docs.oasis-open.org/ns/oasis-exchange/table">
      <front><article-meta><article-id pub-id-type="doi">{doi}</article-id>
        <abstract><p>The provider abstract only describes the research design.</p></abstract>
      </article-meta></front>
      {body}
    </article>""".encode()


class CopernicusJatsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.paper = {
            "doi": DOI, "paper_id": "named-paper", "title": "A study",
            "sources": ["OpenAlex"], "url": f"https://doi.org/{DOI}",
            "source_provenance": [{"source": "OpenAlex"}],
            "abstract": "Only the provider abstract was available.",
        }

    async def test_pdf_timeout_falls_back_to_exact_publisher_sections_and_table(self):
        with patch.object(parser, "_download", side_effect=[TimeoutError(), (article(), XML)]) as download:
            document = await parser.load_paper({**self.paper, "pdf_url": PDF})

        self.assertEqual([call.args[1:] for call in download.call_args_list], [
            (PDF, parser.PDF_LIMIT), (XML, parser.XML_LIMIT),
        ])
        self.assertEqual(document["fulltext_format"], "publisher_jats")
        self.assertEqual(document["provenance"], "fulltext")
        self.assertEqual((document["paper_id"], document["doi"], document["url"]), ("named-paper", DOI, ARTICLE))
        self.assertEqual(document["figures"], [])
        self.assertEqual(document["source_provenance"][-1], {
            "source": "Copernicus Publications", "external_id": DOI, "url": ARTICLE,
        })
        evidence = cite_quote(document, EXCERPT, "Calibrated observations")
        self.assertIsNotNone(evidence)
        self.assertEqual((evidence.quote, evidence.page, evidence.url), (EXCERPT, None, ARTICLE + "#Ch1.S3.SS1"))

        table = document["pages"][-1]
        self.assertEqual(table["locator"], "Calibrated observations › Table 5")
        self.assertEqual(table["source_url"], evidence.url)
        self.assertIsNone(table["page"])
        self.assertEqual(table["text"].split("\n\n")[-3:], ["Instrument Error (mm)", "Raw radar 4.32", "Gauge-adjusted radar 0.76"])

    async def test_publisher_route_can_discover_body_without_a_pdf_link(self):
        with patch.object(parser, "_download", return_value=(article(), XML)) as download:
            document = await parser.load_paper(self.paper)

        self.assertEqual([call.args[1] for call in download.call_args_list], [XML])
        self.assertEqual(document["fulltext_url"], ARTICLE)
        self.assertFalse(document.get("pdf_url"))

    async def test_readable_pdf_keeps_existing_figures_and_does_not_fetch_xml(self):
        pdf_document = {"pages": [{"page": 1}], "figures": [{"figure_id": "one"}], "fulltext_format": "pdf"}
        with patch.object(parser, "_download", return_value=(b"pdf", PDF)) as download, patch.object(
            parser, "parse_pdf", return_value=pdf_document,
        ):
            document = await parser.load_paper({**self.paper, "pdf_url": PDF})

        self.assertEqual([call.args[1] for call in download.call_args_list], [PDF])
        self.assertEqual(document["fulltext_format"], "pdf")
        self.assertEqual(document["figures"], pdf_document["figures"])
        self.assertEqual(document["source_provenance"], self.paper["source_provenance"])

    async def test_wrong_doi_redirect_and_abstract_only_never_claim_publisher_fulltext(self):
        wrong = "10.5194/hess-24-988-2020"
        appendix_only = "<back><app-group><app><p>An isolated appendix.</p></app></app-group></back>"
        empty_table = "<body><table-wrap><label>Table 1</label></table-wrap></body>"
        for data, final in [
            (article(wrong), XML), (article(), XML + "?replacement"), (article(body=""), XML),
            (article(body=appendix_only), XML), (article(body=empty_table), XML),
        ]:
            with self.subTest(final=final, body=data[:95]), patch.object(parser, "_download", return_value=(data, final)):
                document = await parser.load_paper(self.paper)
            self.assertEqual(document["provenance"], "abstract")
            self.assertEqual(document["source_provenance"], self.paper["source_provenance"])
            self.assertEqual(document["pages"][0]["text"], self.paper["abstract"])

    async def test_unrelated_and_nonarticle_dois_do_not_generate_publisher_requests(self):
        for doi in ["10.15468/sample-24-1234-2020", "10.5194/egusphere-2025-34", DOI + "-supplement"]:
            with self.subTest(doi=doi), patch.object(parser, "_download") as download:
                document = await parser.load_paper({**self.paper, "doi": doi})
            download.assert_not_called()
            self.assertEqual(document["provenance"], "abstract")

    def test_long_sections_keep_late_paragraphs_with_the_same_html_anchor(self):
        opening = "A separate calibration paragraph precedes the result. " * 31
        later = "The authors discuss measured environmental conditions. " * 26 + EXCERPT
        body = f"<body><sec id='Ch1.S3'><title>Results</title><p>{opening}</p><p>{later}</p></sec></body>"
        data = article(body=body)
        publisher = parser.parse_jats(data, source_url=ARTICLE, publisher_doi=DOI)
        pmc = parser.parse_jats(data, source_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC123/")

        self.assertEqual(len(publisher["pages"]), 3)
        self.assertEqual(publisher["pages"][-1]["locator"], "Results · part 2")
        self.assertEqual(publisher["pages"][-1]["source_url"], ARTICLE + "#Ch1.S3")
        self.assertLessEqual(len(publisher["pages"][-1]["text"]), parser.PUBLISHER_CHUNK_LIMIT)
        self.assertIn(EXCERPT, publisher["pages"][-1]["text"])
        self.assertEqual(pmc["fulltext_format"], "jats")
        self.assertEqual([page["locator"] for page in pmc["pages"]], ["Abstract", "Results"])
        self.assertNotIn("source_url", pmc["pages"][-1])
