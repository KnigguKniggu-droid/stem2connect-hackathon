import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx

from backend.model_client import ModelUnavailable, json_response


PRIMARY = 8001
HOSTED = 8002
SYNTHESIS = 8003
OLLAMA = 11434

ROUTING_ENV = {
    "EXTRACTOR_BASE_URL": f"http://models.test:{PRIMARY}/v1",
    "EXTRACTOR_MODEL": "adapter",
    "EXTRACTOR_API_KEY": "primary-fixture",
    "EXTRACTOR_FALLBACK_BASE_URL": f"http://models.test:{HOSTED}/v1",
    "EXTRACTOR_FALLBACK_MODEL": "hosted",
    "EXTRACTOR_FALLBACK_API_KEY": "hosted-fixture",
    "SYNTHESIZER_BASE_URL": f"http://models.test:{SYNTHESIS}/v1",
    "SYNTHESIZER_MODEL": "synthesizer",
    "SYNTHESIZER_API_KEY": "synthesizer-fixture",
    "OLLAMA_BASE_URL": f"http://models.test:{OLLAMA}",
    "OLLAMA_EXTRACTOR_MODEL": "local-extractor",
    "OLLAMA_SYNTHESIZER_MODEL": "local-synthesizer",
}


def remote_response(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def local_response(content):
    return httpx.Response(200, json={"message": {"content": content}})


class ModelRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def generate(self, responses, *, task="extractor", environment=None, schema=None):
        self.requests = []
        client_type = httpx.AsyncClient

        def respond(request):
            self.requests.append(request)
            response = responses[request.url.port]
            if isinstance(response, BaseException):
                raise response
            return response

        def client(**kwargs):
            return client_type(transport=httpx.MockTransport(respond), **kwargs)

        with (
            patch.dict(os.environ, {**ROUTING_ENV, **(environment or {})}, clear=True),
            patch("backend.model_client.httpx.AsyncClient", side_effect=client),
        ):
            return await json_response(task, "fixture prompt", schema)

    def assert_routes(self, *ports):
        self.assertEqual([request.url.port for request in self.requests], list(ports))

    async def test_primary_succeeds_with_optional_auth_and_skips_hosted(self):
        payload, model = await self.generate(
            {PRIMARY: remote_response('{"passages": []}')}, environment={"EXTRACTOR_API_KEY": ""},
        )
        self.assertEqual((payload, model), ({"passages": []}, "adapter"))
        self.assert_routes(PRIMARY)
        request, = self.requests
        self.assertEqual(request.url.path, "/v1/chat/completions")
        self.assertNotIn("Authorization", request.headers)
        self.assertEqual(json.loads(request.content)["response_format"], {"type": "json_object"})

    async def test_primary_failures_try_hosted(self):
        for failure in (httpx.Response(401), httpx.ReadTimeout("fixture"), remote_response(None), remote_response([])):
            with self.subTest(failure=failure):
                _, model = await self.generate({PRIMARY: failure, HOSTED: remote_response("{}")})
                self.assertEqual(model, "hosted")
                self.assert_routes(PRIMARY, HOSTED)

    async def test_malformed_primary_and_hosted_base_urls_do_not_prevent_fallback(self):
        bad_url = "http://models.test:invalid/v1"
        _, model = await self.generate(
            {HOSTED: remote_response("{}")}, environment={"EXTRACTOR_BASE_URL": bad_url},
        )
        self.assertEqual(model, "hosted")
        self.assert_routes(HOSTED)
        _, model = await self.generate(
            {OLLAMA: local_response("{}")},
            environment={"EXTRACTOR_BASE_URL": bad_url, "EXTRACTOR_FALLBACK_BASE_URL": bad_url},
        )
        self.assertEqual(model, "local-extractor")
        self.assert_routes(OLLAMA)

    async def test_incomplete_hosted_configuration_keeps_default_fallback(self):
        for field in ("BASE_URL", "MODEL", "API_KEY"):
            with self.subTest(field=field):
                _, model = await self.generate(
                    {PRIMARY: httpx.Response(503), OLLAMA: local_response("{}")},
                    environment={f"EXTRACTOR_FALLBACK_{field}": " ", "HF_TOKEN": "training-fixture"},
                )
                self.assertEqual(model, "local-extractor")
                self.assert_routes(PRIMARY, OLLAMA)

    async def test_attempts_isolate_auth_and_cookies_on_the_same_host(self):
        schema = {"type": "object"}
        _, model = await self.generate(
            {
                PRIMARY: httpx.Response(401, headers={"Set-Cookie": "primary=fixture; Path=/"}),
                HOSTED: httpx.Response(503, headers={"Set-Cookie": "hosted=fixture; Path=/"}),
                OLLAMA: local_response("{}"),
            },
            environment={"MODEL_TIMEOUT_SECONDS": "180"}, schema=schema,
        )
        self.assertEqual(model, "local-extractor")
        self.assert_routes(PRIMARY, HOSTED, OLLAMA)
        self.assertEqual(
            [request.headers.get("Authorization") for request in self.requests],
            ["Bearer primary-fixture", "Bearer hosted-fixture", None],
        )
        for request in self.requests:
            self.assertNotIn("Cookie", request.headers)
            self.assertEqual(request.extensions["timeout"]["read"], 180)
            self.assertEqual(request.extensions["timeout"]["connect"], 4)
        local = self.requests[-1]
        self.assertEqual(local.url.path, "/api/chat")
        self.assertEqual(json.loads(local.content)["format"], schema)

    async def test_synthesis_uses_only_its_configured_provider_and_local_model(self):
        _, model = await self.generate(
            {SYNTHESIS: httpx.Response(503), OLLAMA: local_response("{}")}, task="synthesizer",
        )
        self.assertEqual(model, "local-synthesizer")
        self.assert_routes(SYNTHESIS, OLLAMA)
        self.assertEqual(self.requests[0].headers["Authorization"], "Bearer synthesizer-fixture")
        self.assertNotIn("Authorization", self.requests[1].headers)

    async def test_cancellation_stops_routing_at_the_interrupted_attempt(self):
        attempts = (PRIMARY, HOSTED, OLLAMA)
        for index, port in enumerate(attempts):
            with self.subTest(port=port):
                responses = {previous: httpx.Response(503) for previous in attempts[:index]}
                responses[port] = asyncio.CancelledError()
                with self.assertRaises(asyncio.CancelledError):
                    await self.generate(responses)
                self.assert_routes(*attempts[:index + 1])

    async def test_non_text_content_on_all_routes_surfaces_model_unavailable(self):
        with self.assertRaises(ModelUnavailable):
            await self.generate({PRIMARY: remote_response(None), HOSTED: remote_response(None), OLLAMA: local_response(None)})
        self.assert_routes(PRIMARY, HOSTED, OLLAMA)
