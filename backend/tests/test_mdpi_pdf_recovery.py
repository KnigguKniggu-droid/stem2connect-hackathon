"""Keep the registered publisher copy isolated by URL, DOI and digest."""

import asyncio
import hashlib
import socket
import unittest
from unittest.mock import patch

from backend import parser


class MdpiPdfRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.publisher = "https://www.mdpi.com/2297-8747/30/6/128/pdf?version=1764258248"
        self.paper = {
            "doi": parser.MDPI_CONCRETE_DOI, "paper_id": "paper-rf", "title": "Random forest study",
            "pdf_url": self.publisher, "abstract": "An abstract without the split-specific RMSE.",
            "url": "https://doi.org/10.3390/mca30060128", "sources": ["OpenAlex"],
            "source_provenance": [{"source": "OpenAlex", "pdf_url": self.publisher}],
        }
        self.data = b"%PDF-fixture"
        self.record, _ = parser.VERIFIED_PDF_MIRRORS[parser.MDPI_CONCRETE_DOI]
        self.pinned = {parser.MDPI_CONCRETE_DOI: (self.record, hashlib.sha256(self.data).hexdigest())}

    async def test_signed_out_fallback_has_room_after_dedupe_and_attributes_the_exact_source(self):
        second = "https://www.mdpi.com/2297-8747/30/6/128/pdf"
        third = "https://www.mdpi.com/2297-8747/30/6/128/pdf-vor"
        response = {"pages": [{"page": 20, "text": "RF demonstrates RMSE = 5.72 MPa for the testing dataset."}],
                    "figures": [], "fulltext_format": "pdf"}
        with patch.dict(parser.VERIFIED_PDF_MIRRORS, self.pinned), patch.object(
            parser, "_download", side_effect=[TimeoutError(), TimeoutError(), (self.data, parser.MDPI_CONCRETE_PDF)],
        ) as download, patch.object(parser, "parse_pdf", return_value=response) as parse:
            result = await parser.load_paper({**self.paper, "pdf_urls": [self.publisher, second, third]})

        self.assertEqual([request.args[1] for request in download.call_args_list],
                         [self.publisher, second, parser.MDPI_CONCRETE_PDF])
        parse.assert_called_once_with(self.data, self.paper["paper_id"], parser.MDPI_CONCRETE_PDF)
        self.assertEqual(result["doi"], parser.MDPI_CONCRETE_DOI)
        self.assertEqual(result["pdf_url"], parser.MDPI_CONCRETE_PDF)
        self.assertEqual(result["sources"], ["OpenAlex", self.record["source"]])
        self.assertEqual(result["source_provenance"], [*self.paper["source_provenance"], self.record])
        self.assertEqual(result["license"], "cc-by")

    async def test_changed_digest_keeps_the_abstract_and_never_enters_pdf_parser(self):
        with patch.object(parser, "_download", side_effect=[
            TimeoutError(), (b"%PDF-changed", parser.MDPI_CONCRETE_PDF),
        ]), patch.object(parser, "parse_pdf") as parse:
            result = await parser.load_paper(self.paper)

        parse.assert_not_called()
        self.assertEqual(result["provenance"], "abstract")
        self.assertIn("The publisher PDF did not match the verified version of record.", result["retrieval_notes"])

    async def test_different_doi_cannot_adopt_the_registered_asset(self):
        unrelated = {**self.paper, "doi": "10.3390/mca30060129"}
        with patch.object(parser, "_download") as download, patch.object(parser, "parse_pdf") as parse:
            result = await parser.load_paper({**unrelated, "pdf_url": parser.MDPI_CONCRETE_PDF})

        download.assert_not_called()
        parse.assert_not_called()
        self.assertEqual(result["provenance"], "abstract")

        with patch.object(parser, "_download", return_value=(
            self.data, parser.MDPI_CONCRETE_PDF,
        )), patch.object(parser, "parse_pdf") as parse:
            result = await parser.load_paper(unrelated)

        parse.assert_not_called()
        self.assertEqual(result["provenance"], "abstract")

    async def test_registered_endpoint_requires_exact_final_url_in_addition_to_digest(self):
        with patch.dict(parser.VERIFIED_PDF_MIRRORS, self.pinned), patch.object(
            parser, "_download", side_effect=[TimeoutError(), (self.data, self.publisher)],
        ), patch.object(parser, "parse_pdf") as parse:
            result = await parser.load_paper(self.paper)

        parse.assert_not_called()
        self.assertEqual(result["provenance"], "abstract")

    async def test_cdn_exception_does_not_trust_the_host_or_override_public_dns_check(self):
        loop = asyncio.get_running_loop()
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443))]
        with patch.object(loop, "getaddrinfo", return_value=public) as dns:
            await parser._assert_public(parser.MDPI_CONCRETE_PDF)
            with self.assertRaises(ValueError):
                await parser._assert_public(parser.MDPI_CONCRETE_PDF + "?version=1")
            with self.assertRaises(ValueError):
                await parser._assert_public("https://mdpi-res.com/other-resource.pdf")
            dns.assert_awaited_once_with("mdpi-res.com", 443, type=socket.SOCK_STREAM)

        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with patch.object(loop, "getaddrinfo", return_value=private), self.assertRaises(ValueError):
            await parser._assert_public(parser.MDPI_CONCRETE_PDF)
