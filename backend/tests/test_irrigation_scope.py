import unittest

from backend.irrigation_scope import qualify_irrigation_scope
from backend.schemas import Evidence, MatrixRow, Paper


CLAIM = "Does supplying 75% of full drip irrigation maintain maize grain yield in semi-arid field trials?"


def case(title, quote, direction="SUPPORTS"):
    evidence = Evidence(
        paper_id="paper", source_badge="Publisher", stance=direction,
        quote=quote, locator="PDF page 7", page=7, url="https://example.org/paper.pdf#page=7", verified=True,
    )
    paper = Paper(paper_id="paper", title=title, sources=["Publisher"], evidence=[evidence])
    row = MatrixRow(dimension="maize grain yield", status="CONFOUNDED",
                    consensus_summary="This establishes the proposed yield effect.", evidence=[evidence])
    return row, {paper.paper_id: paper}


class IrrigationScopeTests(unittest.TestCase):
    def test_wheat_does_not_supply_a_maize_yield_direction(self):
        row, papers = case("Deficit irrigation of wheat", "At 70% field capacity, wheat yield fell.", "REFUTES")
        scoped = qualify_irrigation_scope(CLAIM, row, papers)
        self.assertEqual(scoped.status, "UNTESTED")
        self.assertEqual(scoped.dimension, "Cited wheat irrigation study")
        self.assertIn("study evaluates wheat", scoped.consensus_summary)
        self.assertEqual(scoped.evidence, [row.evidence[0].model_copy(update={"stance": "CONTEXT"})])

    def test_etc_is_retained_as_context_for_a_different_treatment(self):
        row, papers = case("Maize yield under drip irrigation", "Mulch with 80% ETc saved water without a yield penalty.")
        scoped = qualify_irrigation_scope(CLAIM, row, papers)
        self.assertEqual(scoped.status, "UNTESTED")
        self.assertIn("80% of crop evapotranspiration", scoped.consensus_summary)
        self.assertIn("75% of full irrigation unresolved", scoped.consensus_summary)
        self.assertEqual(scoped.evidence, [row.evidence[0].model_copy(update={"stance": "CONTEXT"})])
        self.assertIs(qualify_irrigation_scope(CLAIM, scoped, papers), scoped)

    def test_exact_or_cross_crop_questions_keep_their_results(self):
        row, papers = case("Maize yield under drip irrigation",
                           "At 75% of full irrigation, grain yield matched the control; 80% ETc used less water.")
        self.assertIs(qualify_irrigation_scope(CLAIM, row, papers), row)
        row, papers = case("Comparison of maize and wheat", "At 70% FC a crop-specific response was observed.")
        self.assertIs(qualify_irrigation_scope(CLAIM + " How does wheat compare?", row, papers), row)
        self.assertIs(qualify_irrigation_scope(CLAIM + " Consider 65% of full drip irrigation as well.", row, papers), row)


if __name__ == "__main__":
    unittest.main()
