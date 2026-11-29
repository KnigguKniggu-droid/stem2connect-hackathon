import unittest
from unittest.mock import Mock

from backend.named_percentage import citation_identity, named_percentage_request, verify_named_percentage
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

    def test_reworded_detection_claim_keeps_the_exact_request_and_source(self):
        doi = "10.3390/s24092736"
        subject = ("probability of detecting 0.1 mm concrete cracks using median "
                   "absolute deviation at k = 2.5")
        canonical = f"In study {doi}, was the {subject} below 95 percent?"
        natural = ("For 0.1 mm concrete cracks, median absolute deviation at k = 2.5 "
                   f"gave a detection probability below 95 percent in study {doi}.")
        expected = named_percentage_request(canonical, normalize=normalize)
        abstract = "The method detected cracks as narrow as 0.1 mm with a probability of 94%."
        wrong_metric = "At k = 2.5, the mean error for 0.1 mm cracks was 93%."
        wrong_setting = (
            "By using a k value of 2.0, the probability of detecting cracks that have a width of 0.1 mm is 94%."
        )
        result = "By using a k value of 2.5, the probability of detecting cracks that have a width of 0.1 mm is 97%."
        document = self.document(
            f"Abstract: {abstract}", wrong_metric, wrong_setting, result,
            doi=doi, title="Concrete crack detection with median absolute deviation",
        )
        for wording in (
            natural,
            f"Hypothesis: {natural}",
            f"Draft abstract: {natural}",
            f"We hypothesize that the {subject} was below 95 percent in study {doi}.",
            f"In study {doi}, did the {subject} fall below 95 percent?",
            f"Was the {subject} below 95 percent in study {doi}?",
            f"Did the {subject} fall below 95 percent in study {doi}?",
            f"The {subject} was below 95 percent in study {doi}.",
            f"In study {doi}, we hypothesize that median absolute deviation at k = 2.5 "
            "gave a detection probability below 95% for 0.1 mm concrete cracks.",
        ):
            with self.subTest(wording=wording):
                self.assertEqual(named_percentage_request(wording, normalize=normalize), expected)
                proof = self.verify(document, wording)
                self.assertIsNotNone(proof)
                self.assertEqual((proof.stance, proof.evidence.quote, proof.evidence.page), ("REFUTES", result, 4))
                self.assertIn("exactly 97%", proof.summary)

    def test_reworded_claim_does_not_equate_metric_method_or_condition(self):
        sentence = (
            "For 0.1 mm concrete cracks, median absolute deviation at k = 2.5 "
            f"gave a detection probability below 95 percent in study {self.doi}."
        )
        report = (
            "By using a k value of 2.5, the probability of detecting cracks that have a width of 0.1 mm is 97%."
        )
        document = self.document(report, title="Concrete crack detection with median absolute deviation")
        for before, after in (
            ("detection probability", "classification accuracy"),
            ("median absolute deviation", "deep learning"),
            ("0.1 mm", "0.2 mm"),
            ("k = 2.5", "k = 2.9"),
        ):
            with self.subTest(before=before, after=after):
                wording = sentence.replace(before, after)
                self.assertIsNotNone(named_percentage_request(wording, normalize=normalize))
                self.assertIsNone(self.verify(document, wording))

    def test_equivalent_lengths_keep_the_original_verified_source(self):
        document = self.document(self.exact)
        original = self.question()
        proof = self.verify(document, original)
        self.assertIsNotNone(proof)
        for width in ("0.01 cm", "100 μm", "0.0001 m"):
            with self.subTest(width=width):
                self.assertEqual(self.verify(document, original.replace("0.1 mm", width)), proof)
        for width in ("0.1 cm", "0.1 s", "0.010000000000000000000000000000001 cm"):
            with self.subTest(width=width):
                self.assertIsNone(self.verify(document, original.replace("0.1 mm", width)))

    def test_reworded_claim_rejects_compound_or_non_asserted_wording(self):
        sentence = (
            "For 0.1 mm concrete cracks, median absolute deviation at k = 2.5 "
            f"gave a detection probability below 95 percent in study {self.doi}."
        )
        for wording in (
            f"Crack detection was studied. {sentence}",
            f"{sentence} The method also generalizes to every crack width.",
            sentence.replace("gave", "did not give"),
            sentence.replace("gave", "caused"),
            sentence.replace("gave", "may have given"),
            sentence.replace("gave", "proved"),
            sentence.replace("below", "not below"),
            sentence.replace("95 percent", "95 percent and above 70 percent"),
            sentence.replace("0.1 mm", "0.1 mm or 0.2 mm"),
            sentence.replace("k = 2.5", "k = 2.5 or k = 3.5"),
            sentence.replace(self.doi, f"{self.doi} and 10.9876/second"),
            sentence.replace("median absolute deviation", "model from a separate study 10.9876/second"),
            f"Did the probability of detecting 0.1 mm concrete cracks at k = 2.5 fall above 95% in study {self.doi}?",
            f"Did the probability of detecting 0.1 mm concrete cracks at k = 2.5 fall less than 95% "
            f"in study {self.doi}?",
            f"The paper concludes that the probability of detecting 0.1 mm concrete cracks at k = 2.5 was below 95% "
            f"in study {self.doi}.",
            f"The effect on detection probability for 0.1 mm concrete cracks at k = 2.5 was below 95% "
            f"in study {self.doi}.",
            f"In study {self.doi}, we hypothesize that median absolute deviation at k = 2.5 "
            "gave a detection probability below 95% for 0.1 mm concrete cracks. "
            f"In study {self.doi}, we also hypothesize that the mean width estimation error "
            "for 0.1 mm cracks at k = 2.5 was below 50%.",
        ):
            with self.subTest(wording=wording):
                self.assertIsNone(named_percentage_request(wording, normalize=normalize))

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
