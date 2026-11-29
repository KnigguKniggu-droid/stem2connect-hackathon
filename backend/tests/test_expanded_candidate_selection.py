from unittest import TestCase

from backend.fetcher import _record, deduplicate


QUERY = "maize irrigation yield efficiency"
RELEVANT_TITLE = "Maize irrigation across experimental sites"
ABSTRACT = "A controlled field study reports its measured outcome."
NEW_DOI = "10.1234/independent-work"


def discovery(title, source, doi=None, *, query=QUERY, rank=1, **metadata):
    return {
        **_record(title, doi=doi, **metadata),
        "source": source, "matched_query": query, "rank": rank,
    }


def legacy_records(count=9):
    return [
        discovery(f"Established field study {number}", source, f"10.1234/established-{number}",
                  rank=min(number, 8), abstract=ABSTRACT)
        for number in range(1, count + 1)
        for source in ("OpenAlex", "NIH/PMC", "CORE")
    ]


def dois(records, limit=9, **options):
    return [paper["doi"] for paper in deduplicate(records, limit, **options)]


class ExpandedCandidateSelectionTests(TestCase):
    def test_preserves_first_eight_and_uses_highest_ranked_eligible_excluded_doi(self):
        baseline = legacy_records()
        originals = dois(baseline)
        lower = discovery(RELEVANT_TITLE, "OpenAIRE", "10.1234/lower", rank=5, abstract=ABSTRACT)
        earlier_ineligible = discovery(RELEVANT_TITLE, "DataCite", "10.1234/inaccessible", rank=1)
        winner = discovery(RELEVANT_TITLE, "Europe PMC", NEW_DOI, rank=2, abstract=ABSTRACT)

        self.assertEqual(dois(baseline + [lower, earlier_ineligible, winner]), originals[:8] + [NEW_DOI])

    def test_any_explicit_evidence_access_signal_qualifies_at_the_half_match_boundary(self):
        baseline = legacy_records()
        originals = dois(baseline)
        for source, access in (
            ("OpenAIRE", {"pdf_url": "https://example.test/research.pdf"}),
            ("Europe PMC", {"pmc_id": "PMC13000000"}),
            ("DataCite", {"abstract": ABSTRACT}),
        ):
            with self.subTest(source=source):
                candidate = discovery(RELEVANT_TITLE, source, NEW_DOI, **access)
                self.assertEqual(dois(baseline + [candidate]), originals[:8] + [NEW_DOI])

    def test_ignores_metadata_only_missing_doi_and_nonexpansion_sources(self):
        baseline = legacy_records()
        originals = dois(baseline)
        for candidate in (
            discovery(RELEVANT_TITLE, "DataCite", NEW_DOI, abstract=" \t \n"),
            discovery(RELEVANT_TITLE, "OpenAIRE", abstract=ABSTRACT),
            discovery(RELEVANT_TITLE, "Semantic Scholar", NEW_DOI, abstract=ABSTRACT),
            discovery(RELEVANT_TITLE, "Crossref", NEW_DOI, abstract=ABSTRACT),
        ):
            with self.subTest(source=candidate["source"], doi=candidate["doi"]):
                self.assertEqual(dois(baseline + [candidate]), originals)

    def test_never_unions_title_matches_across_separate_queries(self):
        baseline = legacy_records()
        title = "Maize irrigation salinity nitrogen response"
        candidate = [
            discovery(title, "OpenAIRE", NEW_DOI, query="maize irrigation drought fertility yield", abstract=ABSTRACT),
            discovery(title, "Europe PMC", NEW_DOI, query="salinity nitrogen drought fertility yield", abstract=ABSTRACT),
        ]

        self.assertEqual(dois(baseline + candidate), dois(baseline))

    def test_relevance_requires_two_terms_and_at_least_half_of_one_query(self):
        baseline = legacy_records()
        originals = dois(baseline)
        for candidate in (
            discovery("Maize pilot observations", "OpenAIRE", NEW_DOI, query="maize irrigation", abstract=ABSTRACT),
            discovery(RELEVANT_TITLE, "OpenAIRE", NEW_DOI, query="maize irrigation seed fertility yield", abstract=ABSTRACT),
        ):
            with self.subTest(query=candidate["matched_query"]):
                self.assertEqual(dois(baseline + [candidate]), originals)

    def test_legacy_metadata_does_not_count_as_an_independent_new_index_result(self):
        baseline = legacy_records()
        existing_match = discovery("Established field study 1", "Europe PMC", "10.1234/established-1", abstract=ABSTRACT)
        mixed_sources = [
            discovery(RELEVANT_TITLE, "OpenAIRE", "10.1234/mixed", abstract=ABSTRACT),
            discovery(RELEVANT_TITLE, "CORE", "10.1234/mixed", abstract=ABSTRACT),
        ]
        independent = discovery(RELEVANT_TITLE, "DataCite", NEW_DOI, rank=5, abstract=ABSTRACT)
        originals = dois(baseline + [existing_match])

        self.assertEqual(dois(baseline + [existing_match, independent, *mixed_sources]), originals[:8] + [NEW_DOI])

    def test_does_not_displace_an_already_included_independent_candidate(self):
        baseline = legacy_records(8)
        already_included = discovery(RELEVANT_TITLE, "DataCite", "10.1234/already-included", rank=1, abstract=ABSTRACT)
        excluded = discovery(RELEVANT_TITLE, "OpenAIRE", NEW_DOI, rank=2, abstract=ABSTRACT)
        expected = dois(baseline) + [already_included["doi"]]

        self.assertEqual(dois(baseline + [already_included, excluded]), expected)

    def test_explicit_doi_ranking_does_not_use_the_keyword_reservation(self):
        baseline = legacy_records()
        candidate = discovery(RELEVANT_TITLE, "OpenAIRE", NEW_DOI, abstract=ABSTRACT)
        named = {"requested_dois": ("10.1234/established-9", "10.1234/established-8")}
        self.assertEqual(dois(baseline + [candidate], **named), dois(baseline, **named))

        metadata = discovery("Named metadata record", "DataCite", NEW_DOI)
        self.assertEqual(dois(baseline + [metadata], requested_dois=(NEW_DOI,)), [NEW_DOI] + dois(baseline)[:8])

    def test_small_and_unfilled_shortlists_do_not_use_a_reserved_slot(self):
        baseline = legacy_records()
        candidate = discovery(RELEVANT_TITLE, "OpenAIRE", NEW_DOI, abstract=ABSTRACT)

        self.assertEqual(dois(baseline + [candidate], limit=3), dois(baseline, limit=3))
        self.assertEqual(dois(baseline + [candidate], limit=4), dois(baseline, limit=4)[:3] + [NEW_DOI])
        self.assertEqual(dois(legacy_records(2) + [candidate]), dois(legacy_records(2)) + [NEW_DOI])
