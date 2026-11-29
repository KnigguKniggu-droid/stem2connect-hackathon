from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from backend.pipeline import analyze
from backend.schemas import Paper


class AnalysisProgressTests(IsolatedAsyncioTestCase):
    async def test_broad_search_reports_only_stages_as_they_begin(self):
        stages = []
        record = {"paper_id": "sample", "title": "Source study", "sources": ["OpenAlex"]}

        async def expand(*_args):
            self.assertEqual(stages, ["query_expansion"])
            return ["first search", "second search"], "fixture"

        async def search(*_args, **_kwargs):
            self.assertEqual(stages[-1], "literature_search")
            return [record], []

        async def parse(document):
            self.assertEqual(stages[-1], "paper_review")
            return document

        async def synthesize(*_args):
            self.assertEqual(stages[-1], "cross_paper_synthesis")
            return [], [], {}, "fixture"

        with (
            patch("backend.pipeline._queries", side_effect=expand),
            patch("backend.pipeline.search_papers", side_effect=search),
            patch("backend.pipeline.load_paper", side_effect=parse),
            patch("backend.pipeline._extract", AsyncMock(return_value=(Paper.model_validate(record), "fixture"))),
            patch("backend.pipeline.synthesize", side_effect=synthesize),
        ):
            result = await analyze("Do larger prompts affect benchmark accuracy?", "AI", on_stage=stages.append)
        self.assertEqual(stages, ["query_expansion", "literature_search", "paper_review", "cross_paper_synthesis"])
        self.assertEqual(result.stats.paper_candidates, 1)

    async def test_missing_exact_edition_reports_retrieval_without_implied_review(self):
        stages = []

        async def unreachable(document, **_kwargs):
            self.assertEqual(stages, ["literature_search"])
            return document

        with (
            patch("backend.pipeline.load_paper", side_effect=unreachable),
            patch("backend.pipeline._queries", side_effect=AssertionError("Expanded an exact edition.")),
        ):
            result = await analyze("What result appears in arXiv:2404.06654v1?", "AI", on_stage=stages.append)
        self.assertEqual(stages, ["literature_search"])
        self.assertEqual(result.synthesis_matrix[0].status, "UNTESTED")
