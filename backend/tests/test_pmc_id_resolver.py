import json
import os
import unittest
from unittest.mock import AsyncMock, call, patch

import httpx

from backend import parser, pipeline
from backend.schemas import Paper


DOI = "10.1234/exact"
PMCID = "PMC321"
VERSION = f"{PMCID}.2"
RECORD = {"doi": DOI.upper(), "pmcid": PMCID, "requested-id": DOI}


class PmcIdResolverTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_fixed_request_uses_an_optional_contact_and_no_api_key(self):
        for email in ("", "operator@example.org"):
            with self.subTest(email=email):
                observed = []

                def respond(request):
                    observed.append(request)
                    return httpx.Response(200, json={"status": "ok", "records": [RECORD]})

                with patch.dict(os.environ, {"NCBI_EMAIL": email, "NCBI_API_KEY": "would-be-secret"}):
                    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                        self.assertEqual(await parser._resolve_pmcid(client, DOI), PMCID)
                request, = observed
                self.assertEqual(request.method, "GET")
                self.assertEqual(str(request.url.copy_with(query=None)), parser.PMC_ID_CONVERTER)
                expected = {"ids": DOI, "idtype": "doi", "format": "json", "tool": "stem2connect"}
                if email:
                    expected["email"] = email
                self.assertEqual(dict(request.url.params), expected)

    async def test_unavailable_inexact_or_ambiguous_records_are_not_resolved(self):
        alternatives = (
            [],
            [RECORD, RECORD],
            [RECORD, {**RECORD, "pmcid": "PMC876"}],
            {DOI: RECORD},
            ["nonrecord"],
            [{**RECORD, "doi": "10.1234/related"}],
            [{**RECORD, "doi": None}],
            [{**RECORD, "requested-id": "10.1234/related"}],
            [{**RECORD, "status": "error"}],
            [{**RECORD, "errmsg": "not found"}],
            [{**RECORD, "live": False}],
            [{**RECORD, "live": "false"}],
            [{**RECORD, "pmcid": f"{PMCID}.1"}],
            [{**RECORD, "pmcid": "PMC0"}],
            [{**RECORD, "pmcid": "https://pmc.ncbi.nlm.nih.gov/articles/PMC321/"}],
            [{**RECORD, "pmcid": 321}],
        )
        for records in alternatives:
            with self.subTest(records=records):
                transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"status": "ok", "records": records}))
                async with httpx.AsyncClient(transport=transport) as client:
                    self.assertIsNone(await parser._resolve_pmcid(client, DOI))

    async def test_malformed_large_failed_or_redirected_responses_fail_closed(self):
        for status, body, headers in (
            (200, b"<html>", {}),
            (200, b" " * (parser.PMC_ID_RESPONSE_LIMIT + 1), {}),
            (200, b'{"status":"error","records":[]}', {}),
            (302, b"", {"location": "https://example.org/other"}),
            (429, b"", {}),
        ):
            with self.subTest(status=status, headers=headers):
                observed = []

                def respond(request):
                    observed.append(request)
                    return httpx.Response(status, content=body, headers=headers)

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond), follow_redirects=True) as client:
                    self.assertIsNone(await parser._resolve_pmcid(client, DOI))
                self.assertEqual(len(observed), 1)

        def time_out(request):
            raise httpx.ReadTimeout("fixture", request=request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(time_out)) as client:
            self.assertIsNone(await parser._resolve_pmcid(client, DOI))

    async def test_resolution_keeps_oa_doi_version_and_bucket_checks(self):
        publisher = "https://www.mdpi.com/study.pdf"
        bucket = parser.PMC_BUCKET
        jats_path = f"{VERSION}/article.xml"
        metadata = {
            "doi": DOI, "pmcid": PMCID, "is_pmc_openaccess": True, "is_manuscript": False,
            "license_code": "cc-by", "xml_url": f"s3://pmc-oa-opendata/{jats_path}",
        }
        listing = (
            f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            f"<CommonPrefixes><Prefix>{VERSION}/</Prefix></CommonPrefixes></ListBucketResult>"
        )
        article = b"<article><body><sec><title>Results</title><p>The measured outcome is twenty.</p></sec></body></article>"
        paper = {"paper_id": "exact", "doi": DOI, "title": "Exact study", "pdf_url": publisher,
                 "abstract": "Only an abstract is available from the catalog."}
        client_type = httpx.AsyncClient
        for changes, fulltext in (
            ({}, True),
            ({"doi": "10.1234/other"}, False),
            ({"pmcid": "PMC876"}, False),
            ({"is_pmc_openaccess": False}, False),
            ({"xml_url": "https://example.org/article.xml"}, False),
            ({"xml_url": "s3://pmc-oa-opendata/PMC321.3/article.xml"}, False),
        ):
            with self.subTest(changes=changes):
                requests = []

                def respond(request):
                    base = str(request.url.copy_with(query=None))
                    requests.append(base)
                    if base == parser.PMC_ID_CONVERTER:
                        return httpx.Response(200, json={"status": "ok", "records": [
                            {**RECORD, "pdf_url": "https://example.org/untrusted.pdf"},
                        ]})
                    if base == bucket:
                        self.assertEqual(request.url.params["prefix"], f"{PMCID}.")
                        return httpx.Response(200, text=listing)
                    if base == f"{bucket}{VERSION}/{VERSION}.json":
                        return httpx.Response(200, json={**metadata, **changes})
                    if base == publisher:
                        return httpx.Response(403)
                    if base == f"{bucket}{jats_path}" and fulltext:
                        return httpx.Response(200, content=article)
                    self.fail(f"Unexpected request to {base}")

                transport = httpx.MockTransport(respond)
                with (
                    patch.object(
                        parser.httpx, "AsyncClient",
                        side_effect=lambda **options: client_type(transport=transport, **options),
                    ),
                    patch.object(parser, "_assert_public", AsyncMock()),
                ):
                    document = await parser.load_paper(paper, scoped_doi=DOI, retain_pmc_table_source=True)
                self.assertEqual(requests.count(parser.PMC_ID_CONVERTER), 1)
                self.assertEqual(document["provenance"], "fulltext" if fulltext else "abstract")
                if fulltext:
                    source = document["pmc_table_source"]
                    self.assertEqual((source.pmcid, source.version, source.doi, source.xml_url, source.data),
                                     (PMCID, VERSION, DOI, f"{bucket}{jats_path}", article))
                else:
                    self.assertNotIn("pmc_table_source", document)

    async def test_resolver_is_skipped_for_generic_nonmatching_and_already_mapped_records(self):
        paper = {"paper_id": "exact", "doi": DOI, "title": "Exact study", "abstract": "Catalog abstract."}
        with (
            patch.object(parser, "_resolve_pmcid", AsyncMock()) as resolve,
            patch.object(parser, "_pmc_assets", AsyncMock(return_value={})) as assets,
        ):
            await parser.load_paper(paper)
            await parser.load_paper(paper, scoped_doi="10.1234/other")
            await parser.load_paper({**paper, "pmc_id": PMCID}, scoped_doi=DOI)
        resolve.assert_not_awaited()
        assets.assert_awaited_once()
        self.assertEqual(assets.await_args.args[1:], (PMCID, DOI))

    async def test_analyze_opts_in_only_the_named_scoped_paper(self):
        exact = {"paper_id": "exact", "doi": DOI, "title": "Exact study", "sources": ["Fixture"]}
        related = {**exact, "paper_id": "related", "doi": "10.1234/other"}
        for wording, expected in (
            (f"How well did the method in study {DOI} work?", call(exact)),
            (f"In study {DOI}, did RF report an RMSE below 5 MPa for the testing dataset?",
             call(exact, scoped_doi=DOI, retain_pmc_table_source=False)),
            (f"In study {DOI}, was the probability of detecting 0.1 mm cracks at k = 2.5 below 95 percent?",
             call(exact, scoped_doi=DOI, retain_pmc_table_source=True)),
        ):
            def extract(document, *_):
                return Paper(**document), "fixture"

            with (
                self.subTest(wording=wording),
                patch.object(pipeline, "_queries", AsyncMock(return_value=(["one", "two"], "fixture"))),
                patch.object(pipeline, "search_papers", AsyncMock(return_value=([exact, related], []))),
                patch.object(pipeline, "load_paper", AsyncMock(side_effect=lambda paper, **_: paper)) as load,
                patch.object(pipeline, "_extract", AsyncMock(side_effect=extract)),
                patch.object(pipeline, "synthesize", AsyncMock(return_value=([], [], {}, "fixture"))),
            ):
                await pipeline.analyze(wording, "Civil engineering")
                self.assertEqual(load.await_args_list, [expected, call(related)])
