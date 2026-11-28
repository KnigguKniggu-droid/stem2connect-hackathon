import unittest
from unittest.mock import Mock

from backend.named_percentage import citation_identity, verify_named_percentage
from backend.pipeline import cite_quote, normalize


class NamedPercentageTests(unittest.TestCase):
    doi = "10.1234/scoped-pod"
    exact = "At k = 2.5, the detection probability for 0.1 mm cracks is 97%."

    def document(self, *quotes, **fields):
        return {
            "paper_id": self.doi,
            "doi": self.doi,
            "title": "Detection probability",
            "sources": ["Publisher PDF"],
            "fulltext_format": "pdf",
            "pdf_url": "https://example.org/study.pdf",
            "pages": [
                {"page": page, "locator": f"PDF page {page}", "text": quote}
                for page, quote in enumerate(quotes, 1)
            ],
            **fields,
        }

    def question(self, threshold="below 95%", subject="detection probability for 0.1 mm cracks at k = 2.5"):
        return f"In study {self.doi}, was the {subject} {threshold}?"

    def verify(self, document, question=None, cite=None):
        return verify_named_percentage(
            document, question or self.question(), normalize=normalize,
            cite=cite or (lambda quote, locator: cite_quote(document, quote, locator)),
        )

    def test_exact_decimal_boundaries(self):
        document = self.document(self.exact)
        for threshold, stance in (
            ("below 95%", "REFUTES"),
            ("<97.000000001%", "SUPPORTS"),
            ("no greater than 96.999999999%", "REFUTES"),
            ("above 97%", "REFUTES"),
            ("≥ 97%", "SUPPORTS"),
            ("=97.00%", "SUPPORTS"),
            ("equal to 97.000 percent", "SUPPORTS"),
        ):
            with self.subTest(threshold=threshold):
                proof = self.verify(document, self.question(threshold))
                self.assertEqual(proof.stance, stance)
                self.assertIn("exactly 97%", proof.summary)
                self.assertEqual(
                    citation_identity(proof.evidence),
                    (self.doi, self.exact, 1, "PDF page 1", "https://example.org/study.pdf#page=1"),
                )

    def test_source_bounds_only_decide_contained_or_disjoint_intervals(self):
        for bound, threshold, stance in (
            ("over", "at least 97%", "SUPPORTS"),
            ("over", "exactly 97%", "REFUTES"),
            ("over", "above 98%", None),
            ("at least", "above 97%", None),
            ("at least", "below 97%", "REFUTES"),
            ("below", "at least 97%", "REFUTES"),
            ("below", "below 97%", "SUPPORTS"),
            ("below", "below 96%", None),
            ("at most", "below 97%", None),
            ("no more than", "above 97%", "REFUTES"),
            ("about", "above 95%", None),
        ):
            with self.subTest(bound=bound, threshold=threshold):
                document = self.document(self.exact.replace("97%", f"{bound} 97%"))
                proof = self.verify(document, self.question(threshold))
                self.assertEqual(proof.stance if proof else None, stance)

    def test_unsafely_broad_or_unsupported_scope_abstains(self):
        document = self.document(self.exact)
        questions = (
            self.question().replace(self.doi, "10.9876/other"),
            self.question().split(", ", 1)[1],
            self.question(subject="detection probability from 10.9876/other for 0.1 mm cracks at k = 2.5"),
            self.question(subject="detection probability for cracks at k = 2.5 mm"),
            self.question(subject="detection probability for 0.1 mm cracks and 0.2 mm cracks at k = 2.5"),
            self.question(subject="detection probability for 0.1 mm cracks at k = 2.5 to 3.5"),
            self.question(subject="detection probability for 0.1 mm cracks at k = 2.5 in winter"),
            self.question(subject="detection probability for 0.1 mm fissures at k = 2.5"),
            self.question(subject="precision for 0.1 mm cracks at k = 2.5"),
            self.question(subject="detection probability for 0.2 mm cracks at k = 2.5"),
            self.question(subject="detection probability for 0.1 mm cracks at k = 2.0"),
            self.question("not below 95%"),
            self.question("above 94% and below 98%"),
            self.question("below about 95%"),
        )
        for question in questions:
            with self.subTest(question=question):
                self.assertIsNone(self.verify(document, question))

    def test_rejects_ambiguous_or_non_comparable_source_sentences(self):
        for quote in (
            "At k = 2.5, the detection probability for 0.1 mm cracks is discussed. It was 97%.",
            "At k = 2.5, we measured 0.1 mm with a ruler; the detection probability for cracks is 97%.",
            "At k = 2.5, the detection probability for 0.1 mm cracks could be 97%.",
            "At k = 2.5, the detection probability for 0.1 mm cracks is 97% lower than before.",
            "At k = 2.5, the detection probability for 0.1 mm cracks is 97% ± 1%.",
            "At k = 2.5, the detection probability for 0 to 0.1 mm cracks is 97%.",
            "At k = 2.5, the detection probability for 0.1 mm cracks is 97 to 99%.",
            "At k = 2.5, the detection probability for 0.1 mm cracks is 97% and changes elsewhere.",
            "At k = 2.5, no detection probability for 0.1 mm cracks is 97%.",
            "At k = 2.5, the detection probability for 0.1 mm cracks is 97%",
            "At k = 2.5, the detection probability for cracks seen with 0.1 mm camera resolution is 97%.",
            "At k = 2.5, the detection probability for cracks with a camera resolution of 0.1 mm is 97%.",
        ):
            with self.subTest(quote=quote):
                self.assertIsNone(self.verify(self.document(quote)))

    def test_rejects_duplicate_or_competing_verified_sentences(self):
        for quote in (self.exact, self.exact.replace("97%", "96%"), self.exact.replace("97%", "about 96%")):
            with self.subTest(quote=quote):
                cite = Mock()
                self.assertIsNone(self.verify(self.document(self.exact, quote), cite=cite))
                cite.assert_not_called()

    def test_genuine_body_text_and_exact_authoritative_citation_required(self):
        for document in (
            self.document(self.exact, fulltext_format="abstract"),
            self.document(self.exact, fulltext_format="jats"),
            self.document(self.exact, page_count=61, pages_scanned=60),
            self.document(f"Abstract: {self.exact}"),
            self.document(pages=[{"locator": "Abstract", "text": self.exact}]),
            self.document(pages=[{"locator": "Article › Abstract", "section": "Abstract", "text": self.exact}]),
            self.document(self.exact, pdf_url="http://example.org/study.pdf"),
        ):
            with self.subTest(document=document):
                self.assertIsNone(self.verify(document))
        document = self.document(self.exact)
        original = cite_quote(document, self.exact, "PDF page 1", "SUPPORTS")
        proof = self.verify(document, cite=lambda _quote, _locator: original)
        self.assertEqual(proof.stance, "REFUTES")
        self.assertIs(proof.evidence, original)
        for update in (
            {"verified": False}, {"paper_id": "10.9876/other"}, {"page": 2},
            {"locator": "PDF page 2"}, {"quote": self.exact.replace("97%", "87%")},
        ):
            with self.subTest(update=update):
                changed = original.model_copy(update=update)
                self.assertIsNone(self.verify(document, cite=Mock(return_value=changed)))

    def test_publisher_jats_citation(self):
        locator = "Publisher full text › Results"
        url = "https://example.org/article#results"
        document = self.document(
            fulltext_format="publisher_jats",
            pages=[{"locator": locator, "text": self.exact, "source_url": url}],
        )
        proof = self.verify(document)
        self.assertEqual(proof.stance, "REFUTES")
        self.assertEqual(citation_identity(proof.evidence), (self.doi, self.exact, None, locator, url))
