import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from backend import main
from backend.analysis_jobs import AnalysisJobs


JOB_ID = "a" * 32
SECOND_ID = "b" * 32
THIRD_ID = "c" * 32
HYPOTHESIS = "Do quantization outliers change reconstruction error?"
DOMAIN = "Computer architecture"
INPUT = {"hypothesis": HYPOTHESIS, "domain": DOMAIN}


def job_url(job_id=JOB_ID):
    return f"/api/analysis-jobs/{job_id}"


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://testserver")


async def await_status(connection, status, job_id=JOB_ID):
    async with asyncio.timeout(2):
        while True:
            snapshot = (await connection.get(job_url(job_id))).json()
            if snapshot.get("status") == status:
                return snapshot
            await asyncio.sleep(0.005)


class AnalysisJobTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(main, "CACHE", self.cache))
        self.analysis = main.load_preset("quantization").model_copy(update={
            "query_id": "d" * 32, "mode": "live", "hypothesis": HYPOTHESIS, "domain": DOMAIN,
        })

    def keep_worker(self, runner, **limits):
        self.enterContext(patch.object(main, "analyze", runner))
        if limits:
            self.enterContext(patch.object(main, "_new_analysis_jobs", lambda: AnalysisJobs(
                lambda: self.cache, main.save,
                lambda hypothesis, domain, on_stage: runner(hypothesis, domain, on_stage=on_stage), **limits,
            )))

    async def test_response_loss_keeps_running_job_and_durable_result(self):
        entered = asyncio.Event()
        next_stage = asyncio.Event()
        reviewed = asyncio.Event()
        finish = asyncio.Event()
        invocations = []

        async def analyze(hypothesis, domain, *, on_stage):
            invocations.append((hypothesis, domain))
            on_stage("query_expansion")
            entered.set()
            await next_stage.wait()
            on_stage("literature_search")
            on_stage("paper_review")
            on_stage("query_expansion")  # A late callback cannot rewind visible progress.
            reviewed.set()
            await finish.wait()
            on_stage("cross_paper_synthesis")
            return self.analysis

        self.keep_worker(analyze)
        async with main.app.router.lifespan_context(main.app):
            sent = []

            async def receive():
                return {"type": "http.request", "body": json.dumps(INPUT).encode(), "more_body": False}

            async def send(message):
                sent.append(message)
                raise OSError("client disconnected before receiving status")

            # Simulate a failed response write after FastAPI accepted the queued job.
            with self.assertRaises(OSError):
                await main.app({
                    "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                    "http_version": "1.1", "method": "PUT", "scheme": "http", "path": job_url(),
                    "raw_path": job_url().encode(), "root_path": "", "query_string": b"",
                    "headers": [(b"content-type", b"application/json")],
                    "client": ("127.0.0.1", 40000), "server": ("127.0.0.1", 8000),
                }, receive, send)
            self.assertEqual(sent[0]["status"], 202)
            await asyncio.wait_for(entered.wait(), 2)
            async with client() as connection:
                pending = await connection.get(job_url())
                self.assertEqual(pending.headers["cache-control"], "no-store")
                self.assertEqual(pending.json()["stage"], "query_expansion")
                self.assertNotIn(HYPOTHESIS, pending.text)
                unavailable = await connection.get(f"{job_url()}/result")
                self.assertEqual(unavailable.status_code, 409)
                self.assertEqual(unavailable.headers["cache-control"], "no-store")
                repeated = await connection.put(job_url(), json={"hypothesis": f" {HYPOTHESIS} ", "domain": DOMAIN})
                self.assertEqual(repeated.status_code, 202)
                self.assertEqual(repeated.json()["status"], "running")
                conflict = await connection.put(job_url(), json={**INPUT, "domain": "Other field"})
                self.assertEqual(conflict.status_code, 409)
            next_stage.set()
            await asyncio.wait_for(reviewed.wait(), 2)
            async with client() as reopened:
                self.assertEqual((await reopened.get(job_url())).json()["stage"], "paper_review")
                finish.set()
                terminal = await await_status(reopened, "completed")
                self.assertEqual(terminal["stage"], "saving")
                output = await reopened.get(f"{job_url()}/result")
                self.assertEqual(output.status_code, 200)
                self.assertEqual(output.headers["cache-control"], "no-store")
                self.assertEqual(output.json()["query_id"], JOB_ID)
                self.assertEqual(output.json()["hypothesis"], HYPOTHESIS)
        async with main.app.router.lifespan_context(main.app), client() as restarted:
            self.assertEqual((await restarted.get(job_url())).json(), terminal)
            self.assertEqual((await restarted.get(f"{job_url()}/result")).json(), output.json())
            self.assertEqual((await restarted.put(job_url(), json=INPUT)).json(), terminal)
            self.assertEqual((await restarted.delete(job_url())).json(), terminal)
            self.assertEqual((await restarted.put(job_url(), json={**INPUT, "domain": "Other field"})).status_code, 409)
        self.assertEqual(invocations, [(HYPOTHESIS, DOMAIN)])
        self.assertNotIn(HYPOTHESIS, (self.cache / ".jobs" / f"{JOB_ID}.json").read_text(encoding="utf-8"))

    async def test_explicit_cancel_discards_late_callback_and_result(self):
        entered = asyncio.Event()
        canceled = asyncio.Event()

        async def analyze(hypothesis, domain, *, on_stage):
            on_stage("literature_search")
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                on_stage("paper_review")
                canceled.set()
                return self.analysis

        self.keep_worker(analyze)
        async with main.app.router.lifespan_context(main.app), client() as connection:
            self.assertEqual((await connection.put(job_url(), json=INPUT)).json()["status"], "queued")
            await asyncio.wait_for(entered.wait(), 2)
            stopped = await connection.delete(job_url())
            self.assertEqual(stopped.status_code, 200)
            self.assertEqual(stopped.json()["status"], "canceled")
            await asyncio.wait_for(canceled.wait(), 2)
            self.assertEqual((await connection.get(job_url())).json(), stopped.json())
            self.assertEqual(stopped.json()["stage"], "literature_search")
            self.assertEqual((await connection.get(f"{job_url()}/result")).status_code, 409)
        self.assertEqual(list(self.cache.iterdir()), [])

    async def test_pool_bounds_queued_work_and_queue_deadline(self):
        entered = asyncio.Event()
        release = asyncio.Event()
        invocations = []

        async def analyze(hypothesis, domain, *, on_stage):
            invocations.append(hypothesis)
            on_stage("paper_review")
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await release.wait()  # Simulate asynchronous upstream cleanup after logical expiry.
                on_stage("cross_paper_synthesis")
                return self.analysis

        self.keep_worker(analyze, running_limit=1, queued_limit=1, deadline_seconds=0.25)
        async with main.app.router.lifespan_context(main.app), client() as connection:
            try:
                self.assertEqual((await connection.put(job_url(), json=INPUT)).status_code, 202)
                await asyncio.wait_for(entered.wait(), 2)
                self.assertEqual((await connection.put(job_url(SECOND_ID), json=INPUT)).status_code, 202)
                self.assertEqual((await connection.get(job_url(SECOND_ID))).json()["status"], "queued")
                busy = await connection.put(job_url(THIRD_ID), json=INPUT)
                self.assertEqual(busy.status_code, 429)
                self.assertEqual(busy.headers["retry-after"], "3")
                self.assertEqual((await await_status(connection, "timed_out"))["stage"], "paper_review")
                queued = await await_status(connection, "timed_out", SECOND_ID)
                self.assertEqual(queued["stage"], "queued")
                self.assertEqual(invocations, [HYPOTHESIS])
                self.assertEqual((await connection.get(f"{job_url(SECOND_ID)}/result")).status_code, 409)
            finally:
                release.set()
        self.assertEqual(list(self.cache.iterdir()), [])

    async def test_shutdown_stops_inflight_job(self):
        entered = asyncio.Event()
        stopped = asyncio.Event()

        async def analyze(hypothesis, domain, *, on_stage):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        self.keep_worker(analyze)
        async with main.app.router.lifespan_context(main.app), client() as connection:
            self.assertEqual((await connection.put(job_url(), json=INPUT)).status_code, 202)
            await asyncio.wait_for(entered.wait(), 2)
        self.assertTrue(stopped.is_set())
        async with main.app.router.lifespan_context(main.app), client() as restarted:
            self.assertEqual((await restarted.get(job_url())).status_code, 404)
        self.assertEqual(list(self.cache.iterdir()), [])

    async def test_legacy_and_incomplete_saves_are_not_exposed_and_cannot_be_replaced(self):
        main.save(self.analysis.model_copy(update={"query_id": JOB_ID}))
        legacy_file = self.cache / f"{JOB_ID}.json"
        original_data = legacy_file.read_bytes()
        async with main.app.router.lifespan_context(main.app), client() as connection:
            for request_url in (job_url(), f"{job_url()}/result", job_url("A" * 32)):
                missing = await connection.get(request_url)
                self.assertEqual(missing.status_code, 404)
                self.assertEqual(missing.headers["cache-control"], "no-store")
            self.assertEqual((await connection.put(job_url(), json=INPUT)).status_code, 409)
            self.assertEqual(legacy_file.read_bytes(), original_data)
            self.assertEqual(main.load_analysis(JOB_ID).hypothesis, HYPOTHESIS)

    async def test_upstream_error_has_no_request_detail_and_can_be_retried_with_new_id(self):
        async def analyze(hypothesis, domain, *, on_stage):
            on_stage("literature_search")
            raise RuntimeError(hypothesis)

        self.keep_worker(analyze)
        async with main.app.router.lifespan_context(main.app), client() as connection:
            self.assertEqual((await connection.put(job_url(), json=INPUT)).status_code, 202)
            failed = await await_status(connection, "failed")
            self.assertNotIn(HYPOTHESIS, failed["detail"])
            self.assertEqual((await connection.get(f"{job_url()}/result")).status_code, 409)
            self.assertEqual((await connection.put(job_url(SECOND_ID), json=INPUT)).status_code, 202)

    async def test_direct_api_preflight_allows_put_and_delete(self):
        async with main.app.router.lifespan_context(main.app), client() as connection:
            for method in ("PUT", "DELETE"):
                response = await connection.options(job_url(), headers={
                    "Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": method,
                    "Access-Control-Request-Headers": "Content-Type",
                })
                self.assertEqual(response.status_code, 200)
                self.assertIn(method, response.headers["access-control-allow-methods"])
