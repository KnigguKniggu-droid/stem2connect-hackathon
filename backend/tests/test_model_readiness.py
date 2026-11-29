import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx

from backend import main, model_client


OLLAMA = "http://ollama.test:11434"
LOCAL = {
    "OLLAMA_BASE_URL": OLLAMA,
    "OLLAMA_EXTRACTOR_MODEL": "local",
    "OLLAMA_SYNTHESIZER_MODEL": "local",
}


def missing_model(request):
    model = json.loads(request.content)["model"]
    return httpx.Response(404, json={"error": f"model '{model}:latest' not found"})


class ModelReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def get_readiness(self, respond, *, environment=None):
        self.requests = []
        client_type = httpx.AsyncClient

        async def probe(request):
            self.requests.append(request)
            return await respond(request)

        def client(**kwargs):
            return client_type(transport=httpx.MockTransport(probe), **kwargs)

        transport = httpx.ASGITransport(app=main.app)
        async with client_type(transport=transport, base_url="http://workbench.test") as api:
            with (
                patch.dict(os.environ, {**LOCAL, **(environment or {})}, clear=True),
                patch("backend.model_client.httpx.AsyncClient", side_effect=client),
            ):
                health = await api.get("/api/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(set(health.json()), {"status", "presets"})
                self.assertEqual(health.json()["status"], "ok")
                self.assertTrue(health.json()["presets"])
                self.assertEqual(self.requests, [])
                result = await api.get("/api/model-readiness")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        return result.json()

    async def test_both_roles_share_the_exact_local_metadata_probe(self):
        async def show(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), f"{OLLAMA}/api/show")
            self.assertEqual(json.loads(request.content), {"model": "local"})
            self.assertNotIn("Authorization", request.headers)
            return httpx.Response(200, json={"capabilities": ["completion", "tools", "thinking"]})

        result = await self.get_readiness(show)
        self.assertEqual(result, {"extractor": "available", "synthesizer": "available"})
        self.assertEqual(len(self.requests), 1)

    async def test_remote_fallback_preserves_credentials_and_model_id_scope(self):
        hosted_model = "team/adapter?#%"

        async def probe(request):
            if request.url.host == "ollama.test":
                model = json.loads(request.content)["model"]
                if model == "embedding-only":
                    return httpx.Response(200, json={"capabilities": ["embedding"]})
                return missing_model(request)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.content, b"")
            if request.url.port == 8001:
                self.assertEqual(request.headers["Authorization"], "Bearer primary-fixture")
                return httpx.Response(
                    307, headers={"Location": "http://redirect.test/metadata", "Set-Cookie": "primary=fixture; Path=/"},
                )
            self.assertEqual(request.url.host, "api.test")
            self.assertEqual(request.url.port, 8002)
            self.assertEqual(request.url.raw_path, b"/v1/models/team%2Fadapter%3F%23%25")
            self.assertEqual(request.headers["Authorization"], "Bearer fallback-fixture")
            return httpx.Response(200, json={"id": hosted_model})

        result = await self.get_readiness(probe, environment={
            "EXTRACTOR_BASE_URL": "http://api.test:8001/v1/",
            "EXTRACTOR_MODEL": "primary",
            "EXTRACTOR_API_KEY": "primary-fixture",
            "EXTRACTOR_FALLBACK_BASE_URL": "http://api.test:8002/v1",
            "EXTRACTOR_FALLBACK_MODEL": hosted_model,
            "EXTRACTOR_FALLBACK_API_KEY": "fallback-fixture",
            "OLLAMA_SYNTHESIZER_MODEL": "embedding-only",
        })
        self.assertEqual(result, {"extractor": "available", "synthesizer": "unavailable"})
        self.assertCountEqual([request.url.port for request in self.requests], [8001, 8002, 11434, 11434])
        for request in self.requests:
            if request.url.host == "ollama.test":
                self.assertNotIn("Authorization", request.headers)
            self.assertNotIn("Cookie", request.headers)

    async def test_discovery_can_be_unverified_even_with_a_configured_remote(self):
        for remote in (
            httpx.Response(404, json={"error": "path unavailable"}),
            httpx.Response(200, json=["unexpected"]),
            httpx.Response(200, json={"id": "a-different-model"}),
            httpx.Response(200, content=b"not JSON"),
        ):
            with self.subTest(remote=remote):
                async def probe(request):
                    if request.url.host == "ollama.test":
                        return missing_model(request)
                    self.assertEqual(request.url.path, "/v1/models/synth")
                    self.assertNotIn("Authorization", request.headers)
                    return remote

                result = await self.get_readiness(probe, environment={
                    "SYNTHESIZER_BASE_URL": "http://api.test/v1",
                    "SYNTHESIZER_MODEL": "synth",
                })
                self.assertEqual(result, {"extractor": "unavailable", "synthesizer": "unverified"})

    async def test_offline_local_with_no_active_remote_reports_unavailable(self):
        async def offline(request):
            self.assertEqual(request.url.host, "ollama.test")
            raise httpx.ConnectError("Connection refused", request=request)

        result = await self.get_readiness(offline, environment={
            "EXTRACTOR_FALLBACK_BASE_URL": "http://api.test/v1",
            "EXTRACTOR_FALLBACK_MODEL": "locked-provider",
            "EXTRACTOR_FALLBACK_API_KEY": " ",
        })
        self.assertEqual(result, {"extractor": "unavailable", "synthesizer": "unavailable"})
        self.assertEqual(len(self.requests), 1)

    async def test_slow_probe_times_out_without_cancelling_other_roles(self):
        pending = asyncio.Event()
        cancelled = asyncio.Event()

        async def probe(request):
            if request.url.host == "api.test":
                try:
                    await pending.wait()
                finally:
                    cancelled.set()
            if json.loads(request.content)["model"] == "local":
                return httpx.Response(200, json={"capabilities": ["completion"]})
            return missing_model(request)

        with patch.object(model_client, "MODEL_PROBE_TIMEOUT_SECONDS", 0.1):
            result = await asyncio.wait_for(self.get_readiness(probe, environment={
                "OLLAMA_EXTRACTOR_MODEL": "missing-extractor",
                "EXTRACTOR_BASE_URL": "http://api.test/v1",
                "EXTRACTOR_MODEL": "slow",
            }), timeout=2)
        self.assertEqual(result, {"extractor": "unverified", "synthesizer": "available"})
        self.assertTrue(cancelled.is_set())
