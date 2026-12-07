"""Async unit tests for ResilientModel fallback and streaming behavior."""

from __future__ import annotations

from collections.abc import AsyncGenerator
import unittest

from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types
from pydantic import ConfigDict, Field

from support_app.models.resilient_model import (
    DEFAULT_FALLBACK_MESSAGE,
    DEFAULT_FALLBACK_MODELS,
    DEFAULT_PRIMARY_MODEL,
    ResilientModel,
    _to_ollama_chat_model,
    get_resilient_model,
)


class MockLlm(BaseLlm):
    """Lightweight BaseLlm stub for deterministic failure/success scenarios."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    responses: list[LlmResponse] = Field(default_factory=list)
    fail_before_yield: bool = False
    fail_after_yield: bool = False
    generate_calls: list[LlmRequest] = Field(default_factory=list)

    def __init__(
        self,
        model: str,
        *,
        responses: list[LlmResponse] | None = None,
        fail_before_yield: bool = False,
        fail_after_yield: bool = False,
    ) -> None:
        super().__init__(
            model=model,
            responses=responses or [],
            fail_before_yield=fail_before_yield,
            fail_after_yield=fail_after_yield,
            generate_calls=[],
        )

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.generate_calls.append(llm_request)
        if self.fail_before_yield:
            raise RuntimeError(f"{self.model} failed before yield")
        for response in self.responses:
            yield response
        if self.fail_after_yield:
            raise RuntimeError(f"{self.model} failed after yield")


def _text_response(text: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part.from_text(text=text)],
        )
    )


class TestResilientModel(unittest.IsolatedAsyncioTestCase):
    def test_get_resilient_model_defaults(self):
        """Confirms default Ollama model chain via LiteLLM."""
        resilient = get_resilient_model()
        expected = [
            _to_ollama_chat_model(DEFAULT_PRIMARY_MODEL),
            *[_to_ollama_chat_model(m) for m in DEFAULT_FALLBACK_MODELS],
        ]

        self.assertEqual(resilient.model, expected[0])
        self.assertEqual([m.model for m in resilient.models], expected)
        for candidate in resilient.models:
            self.assertTrue(str(candidate.model).startswith("ollama_chat/"))

    def test_get_resilient_model_custom(self):
        """Deduplicates custom fallback lists while preserving order."""
        resilient = get_resilient_model(
            primary_model="qwen2.5-coder:1.5b",
            fallback_models=[
                "qwen2.5-coder:3b",
                "qwen2.5-coder:1.5b",
                "qwen3:4b",
                "qwen2.5-coder:3b",
            ],
            fallback_message="Custom offline message",
        )

        self.assertEqual(
            [m.model for m in resilient.models],
            [
                "ollama_chat/qwen2.5-coder:1.5b",
                "ollama_chat/qwen2.5-coder:3b",
                "ollama_chat/qwen3:4b",
            ],
        )
        self.assertEqual(resilient.fallback_message, "Custom offline message")

    async def test_primary_model_success(self):
        """Verifies fallback models are never invoked when primary succeeds."""
        primary = MockLlm("model-1", responses=[_text_response("Primary ok")])
        fallback = MockLlm("model-2", responses=[_text_response("Fallback")])

        resilient = ResilientModel(models=[primary, fallback])
        results: list[LlmResponse] = []
        async for resp in resilient.generate_content_async(LlmRequest(model="default")):
            results.append(resp)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].content.parts[0].text, "Primary ok")
        self.assertEqual(len(primary.generate_calls), 1)
        self.assertEqual(len(fallback.generate_calls), 0)

    async def test_fallback_on_initial_error(self):
        """Verifies fallback when primary model raises before yielding."""
        fallback_response = _text_response("Fallback response")
        m1 = MockLlm("model-1", fail_before_yield=True)
        m2 = MockLlm("model-2", responses=[fallback_response])

        resilient = ResilientModel(models=[m1, m2])
        req = LlmRequest(model="default")

        results: list[LlmResponse] = []
        async for resp in resilient.generate_content_async(req):
            results.append(resp)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].content.parts[0].text, "Fallback response")
        self.assertEqual(len(m1.generate_calls), 1)
        self.assertEqual(len(m2.generate_calls), 1)
        self.assertEqual(m2.generate_calls[0].model, "model-2")

    async def test_streaming_error_reraised(self):
        """Re-raises mid-stream exceptions without invoking model-2."""
        m1 = MockLlm(
            "model-1",
            responses=[_text_response("partial")],
            fail_after_yield=True,
        )
        m2 = MockLlm("model-2", responses=[_text_response("should not run")])

        resilient = ResilientModel(models=[m1, m2])

        with self.assertRaises(RuntimeError):
            async for _ in resilient.generate_content_async(LlmRequest(model="default")):
                pass

        self.assertEqual(len(m1.generate_calls), 1)
        self.assertEqual(len(m2.generate_calls), 0)

    async def test_all_models_fail_yields_friendly_message(self):
        """Returns graceful final LlmResponse when all candidates fail."""
        m1 = MockLlm("model-1", fail_before_yield=True)
        m2 = MockLlm("model-2", fail_before_yield=True)
        resilient = ResilientModel(
            models=[m1, m2],
            fallback_message=DEFAULT_FALLBACK_MESSAGE,
        )

        results: list[LlmResponse] = []
        async for resp in resilient.generate_content_async(LlmRequest(model="default")):
            results.append(resp)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].content.parts[0].text, DEFAULT_FALLBACK_MESSAGE)
        self.assertEqual(results[0].finish_reason, types.FinishReason.STOP)
        self.assertTrue(results[0].turn_complete)

    def test_agents_use_resilient_model(self):
        """Confirms all 4 agents use ResilientModel."""
        from support_app.agents.billing_support.agent import billing_support_agent
        from support_app.agents.root_agent import root_agent
        from support_app.agents.technical_support.agent import technical_support_agent
        from support_app.agents.triage_agent.agent import triage_agent

        for agent in (
            root_agent,
            triage_agent,
            technical_support_agent,
            billing_support_agent,
        ):
            self.assertIsInstance(agent.model, ResilientModel)


if __name__ == "__main__":
    unittest.main()
