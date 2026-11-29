import unittest
from fractions import Fraction

from backend.pipeline import normalize
from backend.structured_percentage_table import prove_named_percentage_table


ARTICLE = """
<article xmlns:m="http://www.w3.org/1998/Math/MathML">
  <front><article-meta>
    <article-id pub-id-type="doi">10.1234/example</article-id>
    <article-id pub-id-type="pmcid">PMC321</article-id>
    <article-id pub-id-type="pmcid-ver">PMC321.2</article-id>
    <title-group><article-title>Concrete Crack Measurements</article-title></title-group>
  </article-meta></front>
  <body>
    <sec><title>Method</title><p>The filter uses median absolute deviation (MAD).</p></sec>
    <sec><title>3.2. Probability of Detection</title>
      <p><disp-formula><m:math><m:mrow><m:mi>POD</m:mi><m:mo>=</m:mo><m:mfrac>
        <m:mi>hit</m:mi><m:mrow><m:mi>hit</m:mi><m:mo>+</m:mo><m:mi>miss</m:mi></m:mrow>
      </m:mfrac></m:mrow></m:math></disp-formula></p>
      <p>Results are in <xref ref-type="table" rid="detection-counts">Table 4</xref>,
      where a corresponds to the actual crack width, and n is the number of measurements performed
      for the corresponding crack width.</p>
      <p>The values of q are used for the MAD calculation.</p>
    </sec>
  </body>
  <floats-group>
    <table-wrap id="detection-counts">
      <label>Table 4</label><table>
        <thead>
          <tr><th>Crack Width</th><th>Number of<break/>Measurements</th>
            <th colspan="2">Number of Hits for Different q Values</th></tr>
          <tr><th>a (mm)</th><th>n</th><th>q = 7.0</th><th>q = 4.0</th></tr>
        </thead>
        <tbody>
          <tr><td>0.8</td><td>14</td><td>12</td><td>11</td></tr>
          <tr><td>0.2</td><td>30</td><td>19</td><td>28</td></tr>
        </tbody>
      </table>
    </table-wrap>
  </floats-group>
</article>
"""

WIDTH_ARTICLE = """
<article>
  <front><article-meta>
    <article-id pub-id-type="doi">10.1234/example</article-id>
    <article-id pub-id-type="pmcid">PMC321</article-id>
    <article-id pub-id-type="pmcid-ver">PMC321.2</article-id>
  </article-meta></front>
  <body><sec><title>3.2. Width Calculation</title>
    <p>The actual values of width were compared to the estimations made by the method.
    The error was calculated for each case and the mean values were determined for each crack size
    and each q value; these are presented in <xref ref-type="table" rid="width-errors">Table 3</xref>.</p>
  </sec></body>
  <floats-group><table-wrap id="width-errors">
    <label>Table 3</label><table>
      <thead>
        <tr><th rowspan="2">Crack Width (mm)</th><th rowspan="2">Crack Width (Pixels)</th>
            <th colspan="2">Mean Error (%)</th></tr>
        <tr><th>q = 7.0</th><th>q = 4.0</th></tr>
      </thead>
      <tbody>
        <tr><td>0.1</td><td>1</td><td>193</td><td>−4</td></tr>
        <tr><td>0.2</td><td>2</td><td>37</td><td>12</td></tr>
      </tbody>
    </table>
  </table-wrap></floats-group>
</article>
"""


def width_question(width="0.1 mm", setting="7", limit=50):
    return (
        f"In study 10.1234/example, we also hypothesize that the mean width estimation error "
        f"for {width} cracks at q = {setting} was below {limit}%."
    )


class StructuredPercentageTableTests(unittest.TestCase):
    def question(self, parameter="7", condition="0.20", threshold="below 64 percent", doi="10.1234/example"):
        return (
            f"In study {doi}, was the probability of detecting {condition} mm concrete cracks "
            f"using median absolute deviation at q = {parameter} {threshold}?"
        )

    def proof(self, *, article=ARTICLE, question=None):
        return prove_named_percentage_table(article.encode(), question or self.question(), normalize=normalize)

    def test_floating_table_associates_the_exact_row_and_column(self):
        proof = self.proof()
        self.assertIsNotNone(proof)
        self.assertEqual((proof.hits, proof.measurements, proof.percentage), (19, 30, Fraction(190, 3)))
        self.assertEqual((proof.row_header, proof.row_value, proof.column_header), ("a (mm)", "0.2", "q = 7.0"))
        self.assertEqual(proof.denominator_header, "n")
        self.assertEqual(proof.locator, "3.2. Probability of Detection › Table 4")
        self.assertEqual(proof.url, "https://pmc.ncbi.nlm.nih.gov/articles/PMC321/#detection-counts")
        self.assertEqual((proof.evidence_type, proof.doi, proof.version), ("computed_from_table", "10.1234/example", "PMC321.2"))
        self.assertEqual(proof.stance, "SUPPORTS")
        self.assertFalse(hasattr(proof, "quote"))
        self.assertFalse(hasattr(proof, "verified"))
        other_column = self.proof(question=self.question(parameter="4"))
        self.assertEqual((other_column.hits, other_column.stance), (28, "REFUTES"))

    def test_cutoff_uses_exact_fraction_before_display_rounding(self):
        true = self.proof(question=self.question(threshold="above 63.333333333 percent"))
        false = self.proof(question=self.question(threshold="above 63.333333334 percent"))
        self.assertEqual((true.stance, false.stance), ("SUPPORTS", "REFUTES"))

    def test_reworded_claim_uses_the_same_table_row_column_and_method(self):
        statement = (
            "For 0.20 mm concrete cracks, median absolute deviation at q = 7 "
            "gave a detection probability below 64 percent in study 10.1234/example."
        )
        self.assertEqual(self.proof(question=statement), self.proof())
        for before, after in (
            ("detection probability", "classification accuracy"),
            ("median absolute deviation", "standard deviation"),
            ("0.20 mm", "0.25 mm"),
            ("q = 7", "q = 5"),
        ):
            with self.subTest(before=before, after=after):
                self.assertIsNone(self.proof(question=statement.replace(before, after)))

    def test_equivalent_widths_keep_published_cells_and_different_widths_choose_a_different_row(self):
        article = ARTICLE.replace("<td>0.8</td>", "<td>1.0</td>").replace("<td>0.2</td>", "<td>0.1</td>")
        question = self.question(condition="0.1")
        proof = self.proof(article=article, question=question)
        self.assertEqual((proof.row_header, proof.row_value, proof.hits), ("a (mm)", "0.1", 19))

        equivalent = question.replace("0.1 mm", "0.01 cm")
        self.assertEqual(self.proof(article=article, question=equivalent), proof)

        other_width = question.replace("0.1 mm", "0.1 cm")
        distinct = self.proof(article=article, question=other_width)
        self.assertEqual((distinct.row_header, distinct.row_value, distinct.hits), ("a (mm)", "1.0", 12))
        self.assertIsNone(self.proof(article=article.replace("a (mm)", "a (s)"), question=question))
        self.assertIsNone(self.proof(article=article, question=question.replace("0.1 mm", "0.1 s")))
        self.assertIsNone(self.proof(article=article, question=equivalent.replace("q = 7", "q = 5")))

    def test_width_error_keeps_original_mean_cell_and_uses_its_own_numeric_domain(self):
        result = self.proof(article=WIDTH_ARTICLE, question=width_question())
        self.assertEqual((result.metric_header, result.row_header, result.row_value, result.column_header),
                         ("Mean Error (%)", "Crack Width (mm)", "0.1", "q = 7.0"))
        self.assertEqual((result.value, result.unit, result.stance), ("193", "%", "REFUTES"))
        self.assertEqual(result.locator, "3.2. Width Calculation › Table 3")
        self.assertEqual(result.url, "https://pmc.ncbi.nlm.nih.gov/articles/PMC321/#width-errors")
        self.assertEqual(self.proof(article=WIDTH_ARTICLE, question=width_question(width="0.01 cm")), result)
        other_width = self.proof(article=WIDTH_ARTICLE, question=width_question(width="0.2 mm"))
        self.assertEqual((other_width.row_value, other_width.value, other_width.stance), ("0.2", "37", "SUPPORTS"))
        other_setting = self.proof(article=WIDTH_ARTICLE, question=width_question(setting="4", limit=-2))
        self.assertEqual((other_setting.column_header, other_setting.value, other_setting.stance), ("q = 4.0", "−4", "SUPPORTS"))
        higher_cutoff = self.proof(article=WIDTH_ARTICLE, question=width_question(limit=1200))
        self.assertEqual(higher_cutoff.stance, "SUPPORTS")

    def test_width_error_rejects_inapplicable_or_ambiguous_cells(self):
        question = width_question()
        for alternate in (
            width_question(width="0.15 mm"), width_question(width="0.1 s"), width_question(setting="6"),
            question.replace("mean width estimation error", "mean absolute width error"),
            question.replace("mean width estimation error", "detection probability"),
            question.replace("at q = 7", "using deep learning at q = 7"),
        ):
            with self.subTest(question=alternate):
                self.assertIsNone(self.proof(article=WIDTH_ARTICLE, question=alternate))
        for original, changed in (
            ("10.1234/example", "10.1234/other"),
            ("Mean Error (%)", "Mean Accuracy (%)"),
            ("actual values of width", "actual values of depth"),
            ("each crack size", "each image size"),
            ("q = 4.0", "q = 7.00"),
            ("<td>0.2</td>", "<td>0.10</td>"),
        ):
            with self.subTest(changed=changed):
                self.assertIsNone(self.proof(article=WIDTH_ARTICLE.replace(original, changed), question=question))
        self.assertIsNone(self.proof(question=question))

    def test_missing_settings_wrong_method_and_wrong_doi_stay_unresolved(self):
        cases = (
            self.question(parameter="5"),
            self.question(condition="0.25"),
            self.question(doi="10.1234/other"),
            self.question().replace("concrete cracks", "asphalt cracks"),
            self.question().replace("median absolute deviation", "standard deviation"),
            self.question().replace("probability", "precision"),
        )
        for question in cases:
            with self.subTest(question=question):
                self.assertIsNone(self.proof(question=question))

    def test_rejects_ambiguous_headers_cells_and_measurement_definitions(self):
        mutations = (
            ("q = 4.0", "q = 7.00"),
            ('colspan="2"', 'colspan="1"'),
            ("<td>19</td>", '<td rowspan="2">19</td>'),
            ("<td>19</td>", ""),
            ("<td>19</td>", "<td>31</td>"),
            ("<td>30</td>", "<td>0</td>"),
            ("<td>0.8</td>", "<td>0.2</td>"),
            ("a (mm)", "a (cm)"),
            ("Measurements</th>", "Reports</th>"),
            ("for the corresponding crack width.", "for the corresponding crack width after excluding misses."),
            ("<m:mi>miss</m:mi>", "<m:mi>ignored</m:mi>"),
            ("PMC321.2", "PMC251.2"),
            ('ref-type="table"', 'ref-type="figure"'),
            ("used for the MAD calculation", "used for a different calculation"),
        )
        for old, new in mutations:
            with self.subTest(old=old, new=new):
                self.assertIn(old, ARTICLE)
                self.assertIsNone(self.proof(article=ARTICLE.replace(old, new)))

    def test_rejects_conflicting_article_identifiers_and_duplicate_table(self):
        wrong_metadata = ARTICLE.replace(
            "<article-id pub-id-type=\"doi\">10.1234/example</article-id>",
            "<article-id pub-id-type=\"doi\">10.1234/example</article-id>"
            "<article-id pub-id-type=\"doi\">10.1234/other</article-id>",
        )
        duplicate_table = ARTICLE.replace("</floats-group>", '<table-wrap id="detection-counts"/></floats-group>')
        for article in (wrong_metadata, duplicate_table):
            self.assertIsNone(self.proof(article=article))

    def test_rejects_an_xml_entity_for_a_numeric_cell(self):
        article = '<!DOCTYPE article [<!ENTITY hit "19">]>' + ARTICLE.replace("<td>19</td>", "<td>&hit;</td>")
        self.assertIsNone(self.proof(article=article))
