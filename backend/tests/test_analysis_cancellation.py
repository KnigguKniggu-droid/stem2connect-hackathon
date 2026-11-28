import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.main import app, load_preset


HYPOTHESIS = "Do quantization outliers change reconstruction error?"
DOMAIN = "Computer architecture"
QUERY_ID = "b" * 32


class ASGIRequest:
    def __init__(self):
        self.messages = asyncio.Queue()
        self.waiting_for_disconnect = asyncio.Event()
        self.receive_finished = asyncio.Event()
        self.sent = []
        self.body = json.dumps({"hypothesis": HYPOTHESIS, "domain": DOMAIN}).encode()

    async def receive(self):
        if self.body is not None:
            body, self.body = self.body, None
            return {"type": "http.request", "body": body, "more_body": False}
        self.waiting_for_disconnect.set()
        try:
            message = await self.messages.get()
            if isinstance(message, Exception):
                raise message
            return message
        finally:
            self.receive_finished.set()

    async def send(self, message):
        self.sent.append(message)

    async def run(self):
        await app({
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": "/api/analyze", "raw_path": b"/api/analyze", "root_path": "",
            "query_string": b"", "headers": [(b"content-type", b"application/json")],
            "client": ("127.0.0.1", 40000), "server": ("127.0.0.1", 8000),
        }, self.receive, self.send)

    @property
    def status(self):
        return next(message["status"] for message in self.sent if message["type"] == "http.response.start")

    @property
    def response(self):
        body = b"".join(message.get("body", b"") for message in self.sent if message["type"] == "http.response.body")
        return json.loads(body)


class AnalysisCancellationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("backend.main.CACHE", self.cache))
        self.connection = ASGIRequest()
        self.result = load_preset("quantization").model_copy(update={
            "query_id": QUERY_ID, "mode": "live", "hypothesis": HYPOTHESIS, "domain": DOMAIN,
        })

    async def start(self, worker):
        self.enterContext(patch("backend.main.analyze", worker))
        task = asyncio.create_task(self.connection.run())

        async def finish():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        self.addAsyncCleanup(finish)
        await asyncio.wait_for(self.connection.waiting_for_disconnect.wait(), 2)
        return task

    async def test_disconnect_cancels_work_and_leaves_cache_empty(self):
        stopped = asyncio.Event()

        async def analyze(hypothesis, domain):
            self.assertEqual((hypothesis, domain), (HYPOTHESIS, DOMAIN))
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        request = await self.start(analyze)
        self.connection.messages.put_nowait({"type": "http.disconnect"})
        await asyncio.wait_for(request, 2)
        self.assertTrue(stopped.is_set())
        self.assertEqual(self.connection.status, 499)
        self.assertEqual(list(self.cache.iterdir()), [])

    async def test_completed_analysis_returns_and_persists_result(self):
        release = asyncio.Event()

        async def analyze(hypothesis, domain):
            await release.wait()
            return self.result

        request = await self.start(analyze)
        release.set()
        await asyncio.wait_for(request, 2)
        self.assertTrue(self.connection.receive_finished.is_set())
        self.assertEqual(self.connection.status, 200)
        self.assertEqual(self.connection.response, self.result.model_dump(mode="json"))
        stored = (self.cache / f"{QUERY_ID}.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(stored), self.connection.response)

    async def test_disconnect_wins_when_analysis_completes_in_the_same_turn(self):
        release = asyncio.Event()

        async def analyze(hypothesis, domain):
            await release.wait()
            return self.result

        request = await self.start(analyze)
        release.set()
        self.connection.messages.put_nowait({"type": "http.disconnect"})
        await asyncio.wait_for(request, 2)
        self.assertEqual(self.connection.status, 499)
        self.assertEqual(list(self.cache.iterdir()), [])

    async def test_worker_error_releases_disconnect_watcher(self):
        async def analyze(hypothesis, domain):
            await self.connection.waiting_for_disconnect.wait()
            raise RuntimeError("analysis fixture failed")

        request = await self.start(analyze)
        with self.assertRaisesRegex(RuntimeError, "analysis fixture failed"):
            await asyncio.wait_for(request, 2)
        self.assertTrue(self.connection.receive_finished.is_set())
        self.assertEqual(self.connection.status, 500)
        self.assertEqual(list(self.cache.iterdir()), [])

    async def test_receive_error_cancels_work(self):
        stopped = asyncio.Event()

        async def analyze(hypothesis, domain):
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        request = await self.start(analyze)
        self.connection.messages.put_nowait(RuntimeError("receive fixture failed"))
        with self.assertRaisesRegex(RuntimeError, "receive fixture failed"):
            await asyncio.wait_for(request, 2)
        self.assertTrue(stopped.is_set())
        self.assertEqual(list(self.cache.iterdir()), [])

    async def test_server_cancellation_cleans_up_both_tasks(self):
        stopped = asyncio.Event()

        async def analyze(hypothesis, domain):
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        request = await self.start(analyze)
        request.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(request, 2)
        self.assertTrue(stopped.is_set())
        self.assertTrue(self.connection.receive_finished.is_set())
        self.assertEqual(list(self.cache.iterdir()), [])
