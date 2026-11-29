from unittest import TestCase

from backend.additional_index_records import datacite_doi_records, datacite_records, europe_pmc_records


DOI = "10.1234/canopy.v1"
PDF = "https://europepmc.org/articles/PMC13000000?pdf=render"


def europe_item(**kwargs):
    return {
        "id": "43000000", "source": "MED", "doi": DOI.upper(), "pmcid": "PMC13000000",
        "title": "Canopy growth under varied irrigation", "abstractText": "A study with canopy observations.",
        "pubYear": "2026", "journalInfo": {"journal": {"title": "Agricultural Journal"}},
        "isOpenAccess": "Y", "fullTextUrlList": {"fullTextUrl": [
            {"availabilityCode": "S", "documentStyle": "pdf", "url": "https://example.org/subscriber.pdf"},
            {"availabilityCode": "OA", "documentStyle": "html", "url": "https://europepmc.org/articles/PMC13000000"},
            {"availabilityCode": "OA", "documentStyle": "pdf", "url": PDF},
        ]}, **kwargs,
    }


def datacite_item(kind="JournalArticle", identifier=DOI, **kwargs):
    return {
        "type": "dois", "id": identifier.upper(),
        "attributes": {
            "doi": identifier, "types": {"resourceTypeGeneral": kind}, "publicationYear": 2026,
            "titles": [None, {"title": "Canopy model evaluation"}],
            "descriptions": [
                {"descriptionType": "Methods", "description": "Supplementary method notes."},
                {"descriptionType": "Abstract", "description": "An abstract for the indexed work."},
            ],
            "url": "https://repository.example.org/item/42", "contentUrl": ["https://example.org/download.pdf"],
            "container": {"title": "Journal of Test Records"}, **kwargs,
        },
        "relationships": {"client": {"data": {"type": "clients", "id": "cern.zenodo"}}},
    }


class EuropePmcRecordsTests(TestCase):
    def test_core_envelope_retains_source_identity_and_explicit_open_pdf(self):
        record, = europe_pmc_records({"resultList": {"result": [europe_item()]}}, 2)
        self.assertEqual(record, {
            "title": "Canopy growth under varied irrigation", "doi": DOI, "external_id": "MED:43000000",
            "url": "https://europepmc.org/article/MED/43000000", "abstract": "A study with canopy observations.",
            "year": 2026, "pmc_id": "PMC13000000", "pdf_url": PDF, "venue": "Agricultural Journal",
        })

    def test_metadata_never_promotes_unverified_link_to_full_text(self):
        for article in (
            europe_item(isOpenAccess="N"),
            europe_item(fullTextUrlList={"fullTextUrl": [{"availabilityCode": "F", "documentStyle": "pdf", "url": PDF}]}),
            europe_item(fullTextUrlList={"fullTextUrl": [{
                "availabilityCode": "OA", "documentStyle": "pdf", "url": "https://user@example.org/document.pdf",
            }]}),
        ):
            with self.subTest(article=article):
                record, = europe_pmc_records({"resultList": {"result": [article]}}, 1)
                self.assertIsNone(record["pdf_url"])
                self.assertNotIn("pmc_open_access", record)

    def test_skips_invalid_id_and_caps_records_not_input_positions(self):
        valid = europe_item(id="PPR671", source="PPR", pmcid="not-pmc", doi=None, pubYear=True)
        data = {"resultList": {"result": [None, europe_item(id="../bad"), valid, europe_item()]}}
        record, = europe_pmc_records(data, 1)
        self.assertEqual(record["url"], "https://europepmc.org/article/PPR/PPR671")
        self.assertEqual(record["external_id"], "PPR:PPR671")
        self.assertIsNone(record["pmc_id"])
        self.assertIsNone(record["doi"])
        self.assertIsNone(record["year"])

    def test_empty_search_and_invalid_envelope_are_distinct(self):
        self.assertEqual(europe_pmc_records({"resultList": {"result": []}}, 2), [])
        with self.assertRaises(ValueError):
            europe_pmc_records({"resultList": {"result": {}}}, 2)


class DataCiteRecordsTests(TestCase):
    def test_keyword_accepts_article_conference_preprint_thesis_and_report(self):
        kinds = ["JournalArticle", "ConferencePaper", "ConferenceProceeding", "Preprint", "Dissertation", "Report"]
        payload = {"data": [
            datacite_item("Software", "10.1234/software"), datacite_item("Dataset", "10.1234/data"),
            datacite_item("Text", "10.1234/generic-text"),
            *(datacite_item(kind, f"10.1234/{kind.lower()}") for kind in kinds),
            datacite_item("Text", "10.1234/legacy-text", types={"resourceTypeGeneral": "Text", "resourceType": "Doctoral thesis"}),
        ]}
        rows = datacite_records(payload, 20)
        self.assertEqual([row["doi"] for row in rows], [*(f"10.1234/{kind.lower()}" for kind in kinds), "10.1234/legacy-text"])
        self.assertEqual(datacite_records(payload, 1)[0]["doi"], "10.1234/journalarticle")
        self.assertTrue(all(row["pdf_url"] is None for row in rows))

    def test_resolves_repository_name_only_for_the_matching_client_relationship(self):
        included = [
            {"type": "providers", "id": "cern.zenodo", "attributes": {"name": "Unrelated organization"}},
            {"type": "clients", "id": "different.repository", "attributes": {"name": "Other repository"}},
            {"type": "clients", "id": "cern.zenodo", "attributes": {"name": "Zenodo"}},
        ]
        named, = datacite_records({"data": [datacite_item()], "included": included}, 1)
        fallback, = datacite_records({"data": [datacite_item()], "included": included[:2]}, 1)
        self.assertEqual(named["repositories"], [{"id": "cern.zenodo", "name": "Zenodo"}])
        self.assertEqual(fallback["repositories"], [{"id": "cern.zenodo", "name": "cern.zenodo"}])
        self.assertEqual(named["abstract"], "An abstract for the indexed work.")
        self.assertEqual(named["venue"], "Journal of Test Records")

    def test_exact_dataset_remains_metadata_only_with_strict_doi_binding(self):
        payload = {"data": datacite_item("Dataset", url="https://example.org:9999/wrong-port", publicationYear=True)}
        record, = datacite_doi_records(payload, f"https://doi.org/{DOI.upper()}")
        self.assertEqual(record["external_id"], DOI)
        self.assertEqual(record["url"], f"https://doi.org/{DOI}")
        self.assertIsNone(record["pdf_url"])
        self.assertEqual(record["abstract"], "")
        self.assertIsNone(record["year"])
        with self.assertRaises(ValueError):
            datacite_doi_records(payload, "10.1234/neighbor")

    def test_conflicting_provider_identifiers_are_rejected_even_if_one_matches(self):
        item = datacite_item(doi="10.1234/neighbor")
        self.assertEqual(datacite_records({"data": [item]}, 1), [])
        with self.assertRaises(ValueError):
            datacite_doi_records({"data": item}, DOI)
        with self.assertRaises(ValueError):
            datacite_records({"data": {}}, 1)

    def test_repository_ids_cannot_be_inferred_from_landing_host_or_publisher(self):
        record = datacite_item(publisher="Zenodo", url="https://zenodo.org/records/42")
        record["relationships"]["client"]["data"] = {"type": "provider", "id": "cern.zenodo"}
        parsed, = datacite_records({"data": [record]}, 1)
        self.assertEqual(parsed["repositories"], [])
