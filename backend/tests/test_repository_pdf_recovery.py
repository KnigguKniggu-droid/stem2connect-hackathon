import asyncio
import hashlib
import unittest
from unittest.mock import AsyncMock, call, patch

import fitz
import httpx

from backend import fetcher, parser
from backend.pipeline import cite_quote


DOI = "10.3390/w10010071"
OTHER_DOI = "10.3390/w10010072"
PUBLISHER = "https://www.mdpi.com/2073-4441/10/1/71/pdf"
REPOSITORY_URL = "https://lirias.kuleuven.be/1621143"
REPOSITORY_PDF = "https://lirias.kuleuven.be/retrieve/test-pdf"
REPOSITORY_ID = "https://openalex.org/S4306401954"
QUOTE = "The observed measurement was reported at the listed study setting."
SOIL_DOI = "10.3390/s26113291"
SOIL_MIRROR = "https://zenodo.org/records/20643048/files/sensors-26-03291.pdf?download=1"


def document_pdf(first_doi, last_doi):
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((60, 60), f"Research test article DOI: {first_doi}\n{QUOTE}\nReference DOI: {last_doi}")
        return document.tobytes()


class RepositoryPdfRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_allowing_exact_published_zenodo_pdf_does_not_allow_other_files(self):
        dns = AsyncMock(return_value=[(0, 0, 0, "", ("93.184.216.34", 443))])
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", dns):
            await parser._assert_public(SOIL_MIRROR)
            with self.assertRaisesRegex(ValueError, "outside the supported repository list"):
                await parser._assert_public(SOIL_MIRROR.removesuffix("?download=1"))
        dns.assert_awaited_once()

    async def test_transfer_budget_is_extended_only_for_the_large_pinned_pdf(self):
        transport = httpx.MockTransport(lambda _: httpx.Response(200, content=b"published PDF"))
        async with httpx.AsyncClient(transport=transport) as client:
            with (
                patch.object(parser, "_assert_public", AsyncMock()),
                patch.object(asyncio, "timeout", wraps=asyncio.timeout) as budget,
            ):
                await parser._download(client, SOIL_MIRROR, parser.PDF_LIMIT)
                await parser._download(client, PUBLISHER, parser.PDF_LIMIT)
        self.assertEqual(budget.call_args_list, [call(30), call(16)])

    async def test_pinned_zenodo_pdf_recovers_published_copy_within_candidate_cap(self):
        record, _ = parser.VERIFIED_PDF_MIRRORS[SOIL_DOI]
        self.assertEqual(record["pdf_url"], SOIL_MIRROR)
        self.assertEqual(parser.PINNED_PUBLISHER_PDFS[SOIL_MIRROR], SOIL_DOI)
        previous = [f"https://example.edu/soil-{number}.pdf" for number in range(3)]
        paper = {
            "doi": SOIL_DOI, "paper_id": "exact-soil", "title": "Soil moisture article", "abstract": "Short abstract.",
            "pdf_urls": previous, "sources": ["OpenAlex"],
        }
        pdf = document_pdf(SOIL_DOI, OTHER_DOI)
        with (
            patch.dict(parser.VERIFIED_PDF_MIRRORS, {SOIL_DOI: (record, hashlib.sha256(pdf).hexdigest())}),
            patch.object(parser, "_download", side_effect=[TimeoutError(), TimeoutError(), (pdf, SOIL_MIRROR)]) as download,
        ):
            parsed = await parser.load_paper(paper)
        self.assertEqual([call.args[1] for call in download.call_args_list], previous[:2] + [SOIL_MIRROR])
        self.assertEqual(parsed["provenance"], "fulltext")
        self.assertEqual(parsed["license"], "cc-by")
        self.assertIn(record["source"], parsed["sources"])
        self.assertEqual(parsed["source_provenance"], [record])
        self.assertEqual(cite_quote(parsed, QUOTE, "PDF page 1").url, SOIL_MIRROR + "#page=1")

    async def test_openalex_keeps_one_published_repository_copy_from_the_exact_work(self):
        alternate = {"landing_page_url": REPOSITORY_URL, "pdf_url": REPOSITORY_PDF,
                     "version": "publishedVersion", "is_oa": True, "license": "other-oa",
                     "source": {"type": "repository", "id": REPOSITORY_ID, "display_name": "Lirias (KU Leuven)"}}
        publisher = {"landing_page_url": f"https://doi.org/{DOI}", "pdf_url": PUBLISHER, "is_oa": True}
        work = {"id": "https://openalex.org/W123", "doi": f"https://doi.org/{DOI}", "title": "Research article",
                "best_oa_location": publisher,
                "locations": [
                    {**alternate, "pdf_url": "https://example.edu/preprint.pdf", "version": "submittedVersion"},
                    {**alternate, "pdf_url": "https://example.edu/closed.pdf", "is_oa": False},
                    {**alternate, "pdf_url": "https://example.edu/other.pdf", "doi": f"https://doi.org/{OTHER_DOI}"},
                    {**alternate, "pdf_url": "https://example.edu/conflicting.pdf", "doi": f"https://doi.org/{DOI}",
                     "landing_page_url": f"https://doi.org/{OTHER_DOI}"},
                    {**alternate, "pdf_url": "https://example.edu/unidentified.pdf", "source": None},
                    alternate,
                ]}
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=work))) as client:
            records, report = await fetcher._search_provider(client, "OpenAlex", fetcher._openalex_doi, [DOI], 1)
            aliased, = await fetcher._openalex_doi(client, OTHER_DOI, 1)

        self.assertEqual(report["queries"][0]["count"], 1)
        self.assertNotIn("repository_pdf", aliased)
        paper, = fetcher.deduplicate(records, 1, requested_dois=(DOI,))
        self.assertEqual(paper["pdf_urls"], [PUBLISHER])
        self.assertEqual(paper["repository_pdf"], {
            "doi": DOI, "source": "Lirias (KU Leuven)", "url": REPOSITORY_URL,
            "pdf_url": REPOSITORY_PDF, "license": "other-oa",
            "repositories": [{"id": REPOSITORY_ID, "name": "Lirias (KU Leuven)"}],
        })
        broad, = fetcher.deduplicate(records, 1)
        self.assertNotIn("repository_pdf", broad)

    async def test_repository_copy_requires_own_first_page_doi_and_cites_its_pdf(self):
        paper = {
            "doi": DOI, "title": "Research article", "paper_id": "exact-paper", "abstract": "Short abstract.",
            "pdf_url": PUBLISHER, "sources": ["OpenAlex"],
            "repository_pdf": {"doi": DOI, "source": "Lirias (KU Leuven)", "url": REPOSITORY_URL,
                               "pdf_url": REPOSITORY_PDF, "license": "other-oa"},
        }
        with patch.object(parser, "_download", side_effect=[
            TimeoutError(), (document_pdf(DOI, OTHER_DOI), REPOSITORY_PDF),
        ]) as download:
            parsed = await parser.load_paper(paper)
        self.assertEqual([call.args[1] for call in download.call_args_list], [PUBLISHER, REPOSITORY_PDF])
        self.assertEqual(parsed["provenance"], "fulltext")
        self.assertEqual(parsed["license"], "other-oa")
        self.assertEqual(parsed["sources"], ["OpenAlex", "Lirias (KU Leuven)"])
        self.assertEqual(parsed["source_provenance"][0]["pdf_url"], REPOSITORY_PDF)
        evidence = cite_quote(parsed, QUOTE, "PDF page 1")
        self.assertIsNotNone(evidence)
        self.assertEqual(evidence.url, REPOSITORY_PDF + "#page=1")

        with patch.object(parser, "_download", side_effect=[
            (document_pdf(OTHER_DOI, DOI), REPOSITORY_PDF), TimeoutError(),
        ]) as download:
            wrong = await parser.load_paper(paper)
        self.assertEqual([call.args[1] for call in download.call_args_list], [PUBLISHER, REPOSITORY_PDF])
        self.assertEqual(wrong["provenance"], "abstract")
        self.assertIn("The repository PDF could not be verified for the requested DOI.", wrong["retrieval_notes"])

    async def test_new_publisher_asset_rejects_wrong_doi_and_hash_drift(self):
        doi = "10.3390/w9120988"
        record, _ = parser.VERIFIED_PDF_MIRRORS[doi]
        publisher_pdf = record["pdf_url"]
        self.assertEqual(parser.PINNED_PUBLISHER_PDFS[publisher_pdf], doi)
        paper = {"doi": doi, "title": "Research article", "paper_id": "pin", "abstract": "Short abstract."}
        with patch.object(parser, "_download") as download:
            result = await parser.load_paper({**paper, "doi": OTHER_DOI, "pdf_url": publisher_pdf})
        download.assert_not_called()
        self.assertEqual(result["provenance"], "abstract")

        pdf = document_pdf(doi, OTHER_DOI)
        with patch.dict(parser.VERIFIED_PDF_MIRRORS, {doi: (record, hashlib.sha256(pdf).hexdigest())}):
            with patch.object(parser, "_download", return_value=(document_pdf(OTHER_DOI, doi), publisher_pdf)):
                wrong = await parser.load_paper(paper)
            with patch.object(parser, "_download", return_value=(pdf, publisher_pdf)):
                accepted = await parser.load_paper(paper)
        self.assertEqual(wrong["provenance"], "abstract")
        self.assertIn("The publisher PDF did not match the verified version of record.", wrong["retrieval_notes"])
        self.assertEqual(accepted["provenance"], "fulltext")
        self.assertEqual(accepted["source_provenance"], [record])
