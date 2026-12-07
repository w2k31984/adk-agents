"""Resilient LLM model with automatic retries and fallback models via Ollama."""

from collections.abc import AsyncGenerator
import logging
import os
from typing import Optional

from dotenv import load_dotenv
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.adk.models.lite_llm import LiteLlm
from google.genai import types
from pydantic import ConfigDict, Field, model_validator

load_dotenv()

logger = logging.getLogger(__name__)

# Use ollama_chat/ (not ollama/) so ADK tool-calling works correctly.
DEFAULT_PRIMARY_MODEL: str = os.getenv(
    "OLLAMA_MODEL", "qwen2.5-coder-3b-64k:latest"
)
DEFAULT_FALLBACK_MODELS: list[str] = [
    name.strip()
    for name in os.getenv(
        "OLLAMA_FALLBACK_MODELS", "qwen2.5-coder:7b,qwen3:4b"
    ).split(",")
    if name.strip()
]
DEFAULT_FALLBACK_MESSAGE: str = (
    "Disculpa, el servicio no está disponible en este momento. "
    "Por favor, intenta de nuevo más tarde."
)
DEFAULT_OLLAMA_API_BASE: str = os.getenv(
    "OLLAMA_API_BASE", "http://127.0.0.1:11434"
)


def _to_ollama_chat_model(model_name: str) -> str:
    """Normalize a bare Ollama tag into the LiteLLM ollama_chat provider id."""
    if model_name.startswith("ollama_chat/") or model_name.startswith("ollama/"):
        return model_name.replace("ollama/", "ollama_chat/", 1)
    return f"ollama_chat/{model_name}"


class ResilientModel(BaseLlm):
    """A resilient LLM implementation that wraps multiple candidate models."""

    model_config = ConfigDict(
        arbitrary_types_allowed=True,
    )

    model: str = "resilient-model"
    models: list[BaseLlm] = Field(default_factory=list)
    fallback_message: str = DEFAULT_FALLBACK_MESSAGE

    @model_validator(mode="after")
    def _sync_model_name(self) -> "ResilientModel":
        """Synchronize the model name with the primary candidate model if default."""
        if self.models and self.model == "resilient-model":
            self.model = self.models[0].model
        return self

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        """Generates content for a single model turn, falling back to secondary models if needed."""
        for sub_model in self.models:
            req = llm_request.model_copy(deep=True)
            req.model = sub_model.model
            has_yielded = False
            try:
                async for response in sub_model.generate_content_async(
                    req, stream=stream
                ):
                    has_yielded = True
                    yield response
                if has_yielded:
                    return
                logger.warning(
                    "Model '%s' completed without yielding any response. Attempting next fallback model.",
                    sub_model.model,
                )
            except Exception as e:
                if has_yielded:
                    logger.error(
                        "Error during response generation from model '%s': %s. "
                        "Re-raising exception since response streaming had already started.",
                        sub_model.model,
                        e,
                        exc_info=True,
                    )
                    raise
                logger.warning(
                    "Model '%s' failed before yielding response: %s. Falling back to next model.",
                    sub_model.model,
                    e,
                )

        logger.error("All models in ResilientModel failed to generate content.")
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=self.fallback_message)],
            ),
            partial=False,
            finish_reason=types.FinishReason.STOP,
            turn_complete=True,
        )


def get_resilient_model(
    primary_model: str = DEFAULT_PRIMARY_MODEL,
    fallback_models: Optional[list[str]] = None,
    fallback_message: Optional[str] = None,
) -> ResilientModel:
    """Factory creating a ResilientModel backed by local Ollama models."""
    os.environ.setdefault("OLLAMA_API_BASE", DEFAULT_OLLAMA_API_BASE)

    if fallback_models is None:
        fallback_models = list(DEFAULT_FALLBACK_MODELS)

    candidate_names: list[str] = [_to_ollama_chat_model(primary_model)]
    for model_name in fallback_models:
        normalized = _to_ollama_chat_model(model_name)
        if normalized not in candidate_names:
            candidate_names.append(normalized)

    models: list[BaseLlm] = [
        LiteLlm(model=name, api_base=os.environ["OLLAMA_API_BASE"])
        for name in candidate_names
    ]

    kwargs: dict[str, object] = {
        "model": candidate_names[0],
        "models": models,
    }
    if fallback_message is not None:
        kwargs["fallback_message"] = fallback_message

    return ResilientModel(**kwargs)
