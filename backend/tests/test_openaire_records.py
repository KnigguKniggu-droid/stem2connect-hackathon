"""Check the OpenAIRE Graph v3 search response boundary."""

import unittest

from backend.openaire_records import openaire_records


DOI = "10.3390/s24092736"
SECOND_DOI = "10.3390/s24092737"


def pid(scheme, value):
    return {"scheme": scheme, "value": value}


def product(**overrides):
    return {
        "type": "publication", "id": "doi_dedup___::graph-id", "mainTitle": "Crack Detection &amp; Thresholding",
        "publicationDate": "2024-04-25", "container": {"name": "Sensors &amp; Analysis"},
        "pids": [pid("doi", DOI), pid("pmc", "PMC11086315")],
        "descriptions": ["<jats:p> Indexed abstract only. </jats:p>"],
        "collectedFrom": [{"key": "openaire____::crossref", "value": "Crossref"}],
        "instances": [{
            "urls": ["https://publisher.example.org/download/article.pdf"],
            "hostedBy": {"key": "opendoar____::pmc", "value": "PubMed Central"},
            "collectedFrom": {"key": "openaire____::crossref", "value": "Crossref"},
        }],
        **overrides,
    }


class OpenaireRecordTests(unittest.TestCase):
    def test_exact_lookup_normalizes_identical_pids_and_preserves_recorded_sources(self):
        entry = product(pids=[pid("doi", DOI), pid("DOI", "HTTPS://DOI.ORG/10.3390/S24092736"),
                              pid("pmc", "PMC11086315")])
        found, = openaire_records({"results": [entry]}, 1, doi="doi:10.3390/S24092736")
        self.assertEqual(found, {
            "title": "Crack Detection & Thresholding", "doi": DOI, "external_id": entry["id"],
            "url": f"https://doi.org/{DOI}", "abstract": "Indexed abstract only.", "year": 2024,
            "pmc_id": "PMC11086315", "venue": "Sensors & Analysis",
            "repositories": [{"id": "openaire____::crossref", "name": "Crossref"},
                             {"id": "opendoar____::pmc", "name": "PubMed Central"}],
        })

    def test_distinct_or_unverified_doi_aliases_do_not_match(self):
        entries = [
            product(pids=[pid("doi", DOI), pid("doi", SECOND_DOI)]),
            product(pids=[pid("doi", SECOND_DOI)], originalIds=[DOI]),
            product(pids=[], originalIds=[DOI], instances=[{"pids": [pid("doi", DOI)]}]),
            product(pids=[pid("doi", DOI)] + [None] * 64 + [pid("doi", SECOND_DOI)]),
        ]
        self.assertEqual(openaire_records({"results": entries}, 8, doi=DOI), [])
        self.assertEqual(openaire_records({"results": entries[:1]}, 8), [])

    def test_only_clear_pmc_pids_on_the_doi_product_can_enter_the_loader(self):
        established = product(pids=[pid("doi", DOI), pid("pmcid-lookalike", "PMC999"),
                                    pid("pmc", "PMC11086315"), pid("pmc", "PMC11086316")],
                              originalIds=["PMC555"], instances=[{"pids": [pid("pmc", "PMC123")] }])
        found, = openaire_records({"results": [established]}, 1, doi=DOI)
        self.assertIsNone(found["pmc_id"])
        del established["pids"][2:]
        found, = openaire_records({"results": [established]}, 1)
        self.assertIsNone(found["pmc_id"])

    def test_provenance_excludes_unbound_instances_placeholders_and_source_name_guesses(self):
        entry = product(sources=["Name without an ID"], instances=[
            {"pids": [pid("doi", SECOND_DOI)], "hostedBy": {"key": "opendoar____::wrong", "value": "Other work"}},
            {"hostedBy": {"key": "opendoar____::placeholder", "value": "Unknown Repository"}},
            {"hostedBy": {"key": "path?bad", "value": "Malformed identifier"}},
            {"collectedFrom": {"value": "Missing identifier"}},
            {"pids": [pid("doi", DOI)], "hostedBy": {"key": "opendoar____::legitimate", "value": "Repo &amp; Records"}},
        ])
        found, = openaire_records({"results": [entry]}, 1, doi=DOI)
        self.assertEqual(found["repositories"], [
            {"id": "openaire____::crossref", "name": "Crossref"},
            {"id": "opendoar____::legitimate", "name": "Repo & Records"},
        ])

    def test_doi_less_publication_uses_only_safe_landing_and_no_pmc_download_identity(self):
        landing = "https://repository.university.edu/record/420"
        entry = product(pids=[pid("pmc", "PMC123")], instances=[{"urls": [
            "https://127.0.0.1/record", "https://fake.local/record", "http://repository.university.edu/record",
            f"https://doi.org/{DOI}", "https://repository.university.edu/record/%2Epdf/", landing,
        ]}])
        found, = openaire_records({"results": [entry]}, 1)
        self.assertEqual(found["url"], landing)
        self.assertIsNone(found["doi"])
        self.assertIsNone(found["pmc_id"])
        self.assertNotIn("pdf_url", found)

    def test_limit_counts_valid_publications_and_rejects_old_envelopes(self):
        entries = [product(type="dataset"), None, product(mainTitle=""), product(), product(id="second")]
        found, = openaire_records({"results": entries}, 1)
        self.assertEqual(found["external_id"], "doi_dedup___::graph-id")
        self.assertEqual(openaire_records({"header": {"numFound": 0}, "results": []}, 1), [])
        self.assertEqual(openaire_records({"results": entries}, 0), [])
        with self.assertRaisesRegex(ValueError, "unrecognized v3 search response"):
            openaire_records({"response": {"results": entries}}, 1)
