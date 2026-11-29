import unittest
from unittest.mock import AsyncMock, patch

import httpx
import pymupdf

from backend import parser
from backend.arxiv_edition import ARXIV_PIN, ArxivEdition, arxiv_editions, arxiv_metadata


RULER_V1 = ArxivEdition("2404.06654", 1)


def pdf(pin, *, rotate=90):
    with pymupdf.open() as document:
        page = document.new_page(width=612, height=792)
        page.insert_text((100, 100), "The measured context-window accuracy was 87.0 percent.")
        page.insert_text((28, 700), f"arXiv:{pin} [cs.CL] 9 Apr 2024", rotate=rotate)
        return document.tobytes()


def html(pin):
    return f"""<html><head><title>ExampleLong title</title></head><body>
    <div id="infobox"><div id="watermark-tr">arXiv:{pin} [cs.CL] 9 Apr 2024</div></div>
    <article><h1 class="ltx_title_document"><span>Example</span><br>Long title</h1>
    <figure id="S3.T3"><table><tr><td>87.0</td></tr></table></figure></article></body></html>""".encode()


class ExplicitArxivEditionTests(unittest.TestCase):
    def test_aliases_deduplicate_pin_without_erasing_distinct_editions(self):
        self.assertEqual(
            arxiv_editions(
                "arXiv: 2404.06654v1, https://export.arxiv.org/pdf/2404.06654v1.pdf#page=6, "
                "[v1 table](https://arxiv.org/html/2404.06654v1#S3.T3), "
                "https://doi.org/10.48550/arXiv.2404.06654v2. "
                "Legacy arXiv:math.GT/0309136v3 and DOI 10.48550/arxiv.math%2F0309136v3."
            ),
            (RULER_V1, ArxivEdition("2404.06654", 2), ArxivEdition("math/0309136", 3)),
        )

    def test_malformed_or_unversioned_references_do_not_trigger_an_edition(self):
        for reference in (
            "2404.06654v1", "arXiv:2404.06654", "10.48550/arxiv.2404.06654",
            "arXiv:2413.06654v1", "arXiv:2404.06654v0", "arXiv:2404.06654v01",
            "arXiv:2404.06654v1b", "arXiv:2404.06654v1.2", "arXiv:2404.06654v1/suffix",
            "https://arxiv.org.example/pdf/2404.06654v1", "https://elsewhere.org/pdf/2404.06654v1",
            "https://arxiv.org@elsewhere.org/pdf/2404.06654v1", "https://arxiv.org/pdf/2404.06654v1.pdf.txt",
        ):
            with self.subTest(reference=reference):
                self.assertEqual(arxiv_editions(reference), ())

    def test_canonical_lookup_metadata_never_advertises_edition_content(self):
        self.assertTrue(ARXIV_PIN.fullmatch(RULER_V1.pin))
        metadata = arxiv_metadata(RULER_V1)
        self.assertEqual(metadata["paper_id"], "paper-56d785809c76abcdab47")
        self.assertEqual(metadata["doi"], "10.48550/arxiv.2404.06654")
        self.assertEqual(metadata["url"], "https://arxiv.org/abs/2404.06654v1")
        self.assertEqual(metadata["sources"], ["arXiv"])
        self.assertEqual(metadata["title"], "arXiv:2404.06654v1")
        self.assertNotIn("pdf_url", metadata)
        self.assertNotIn("arxiv_version", metadata)


class ArxivEditionLoaderTests(unittest.IsolatedAsyncioTestCase):
    async def load(self, responses, *, keep_tables=True, paper=None):
        requested = []

        def serve(request):
            url = str(request.url)
            requested.append(url)
            return responses.get(url, httpx.Response(404))

        original = httpx.AsyncClient
        with (
            patch.object(parser, "_assert_public", new_callable=AsyncMock),
            patch.object(parser.httpx, "AsyncClient", side_effect=lambda **kwargs: original(
                transport=httpx.MockTransport(serve), **kwargs,
            )),
        ):
            result = await parser.load_paper(
                paper or arxiv_metadata(RULER_V1), arxiv_edition=RULER_V1, retain_arxiv_table_source=keep_tables,
            )
        return result, requested

    async def test_exact_pdf_pages_and_html_table_source_are_bound(self):
        result, requested = await self.load({
            RULER_V1.pdf_url: httpx.Response(200, content=pdf(RULER_V1.pin)),
            RULER_V1.html_url: httpx.Response(200, content=html(RULER_V1.pin)),
        })
        self.assertCountEqual(requested, [RULER_V1.pdf_url, RULER_V1.html_url])
        self.assertEqual(result["arxiv_version"], RULER_V1.pin)
        self.assertEqual(result["pdf_url"], RULER_V1.pdf_url)
        self.assertEqual(result["fulltext_format"], "pdf")
        self.assertIn("87.0 percent", result["pages"][0]["text"])
        self.assertEqual(result["arxiv_table_url"], RULER_V1.html_url)
        self.assertEqual(result["arxiv_table_html"], html(RULER_V1.pin).decode())
        self.assertEqual(result["title"], "Example Long title")
        self.assertEqual(result["source_provenance"], [{
            "source": "arXiv", "external_id": RULER_V1.pin,
            "url": RULER_V1.abstract_url, "pdf_url": RULER_V1.pdf_url,
        }])

    async def test_latest_or_host_redirect_never_contacted_and_latest_provider_text_ignored(self):
        paper = {
            **arxiv_metadata(RULER_V1), "pdf_url": "https://arxiv.org/pdf/2404.06654",
            "abstract": "Latest abstract", "core_text": {"text": "Latest repository text", "url": "https://core.ac.uk/1"},
            "source_provenance": [{"source": "CORE", "pdf_url": "https://core.ac.uk/latest"}],
        }
        result, requested = await self.load({
            RULER_V1.pdf_url: httpx.Response(302, headers={"location": "/pdf/2404.06654"}),
            RULER_V1.html_url: httpx.Response(307, headers={"location": "https://elsewhere.org/html/2404.06654v1"}),
        }, paper=paper)
        self.assertCountEqual(requested, [RULER_V1.pdf_url, RULER_V1.html_url])
        self.assertEqual(result["provenance"], "metadata")
        self.assertEqual(result["pages"], [])
        for key in ("arxiv_version", "arxiv_table_html", "pdf_url", "abstract", "core_text", "source_provenance"):
            self.assertNotIn(key, result)

    async def test_exact_urls_cannot_override_another_version_inside_the_body(self):
        result, requested = await self.load({
            RULER_V1.pdf_url: httpx.Response(200, content=pdf("2404.06654v3")),
            RULER_V1.html_url: httpx.Response(200, content=html("2404.06654v3")),
        })
        self.assertCountEqual(requested, [RULER_V1.pdf_url, RULER_V1.html_url])
        self.assertEqual(result["provenance"], "metadata")
        self.assertNotIn("arxiv_version", result)

    async def test_exact_html_is_usable_when_pdf_stamp_is_missing(self):
        result, _ = await self.load({
            RULER_V1.pdf_url: httpx.Response(200, content=pdf(RULER_V1.pin, rotate=0)),
            RULER_V1.html_url: httpx.Response(200, content=html(RULER_V1.pin)),
        })
        self.assertEqual(result["arxiv_version"], RULER_V1.pin)
        self.assertEqual(result["fulltext_format"], "arxiv_html")
        self.assertEqual(result["fulltext_url"], RULER_V1.html_url)
        self.assertEqual(result["pages"], [])
        self.assertNotIn("pdf_url", result)

    async def test_pdf_only_request_skips_html_and_article_body_cannot_supply_header(self):
        pdf_request, requested = await self.load({
            RULER_V1.pdf_url: httpx.Response(200, content=pdf(RULER_V1.pin)),
        }, keep_tables=False)
        self.assertEqual(requested, [RULER_V1.pdf_url])
        self.assertEqual(pdf_request["arxiv_version"], RULER_V1.pin)
        self.assertNotIn("arxiv_table_html", pdf_request)

        for bad_html in (
            b'<article><div id="watermark-tr">arXiv:2404.06654v1</div></article>',
            b'<div id="watermark-tr">arXiv:2404.06654v1</div>',
        ):
            html_request, _ = await self.load({RULER_V1.html_url: httpx.Response(200, content=bad_html)})
            self.assertNotIn("arxiv_version", html_request)

    async def test_wrong_doi_does_not_bind_to_requested_arxiv_source(self):
        result, requested = await self.load({}, paper={**arxiv_metadata(RULER_V1), "doi": "10.1234/unrelated"})
        self.assertEqual(requested, [])
        self.assertIsNone(result["url"])
        self.assertNotIn("arxiv_version", result)
