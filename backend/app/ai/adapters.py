"""Common provider adapter contract for Nova.

Phase 3A intentionally ships adapters that cannot make network calls. Gemini,
OpenAI and Anthropic adapters inherit the same typed interface so Phase 3B can
implement generation without changing route, policy or UI code.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Optional, Sequence

from backend.app.ai.credentials import validate_secret_input
from backend.app.ai.errors import (
    AIProviderAdapterNotImplementedError,
    AIVerificationUnavailableError,
)
from backend.app.ai.types import (
    AIRequest,
    AIResponse,
    AIStreamEvent,
    AIModelCapabilities,
    AIModelDescriptor,
)


class AIProviderAdapter:
    provider_key: str
    display_name: str
    description: str
    credential_format_hint: str = ""
    models: Sequence[AIModelDescriptor] = ()

    def get_model(self, model_id: str) -> Optional[AIModelDescriptor]:
        for model in self.models:
            if model.model_id == model_id:
                return model
        return None

    def capabilities(self, model_id: str) -> Optional[AIModelCapabilities]:
        model = self.get_model(model_id)
        return model.capabilities if model else None

    def validate_credential(self, secret: str) -> str:
        return validate_secret_input(secret)

    def generate(self, request: AIRequest, credential: str) -> AIResponse:
        raise AIProviderAdapterNotImplementedError(
            f"{self.display_name} generation is not implemented until Phase 3B.",
            provider_key=self.provider_key,
        )

    def stream(self, request: AIRequest, credential: str) -> Iterator[AIStreamEvent]:
        raise AIProviderAdapterNotImplementedError(
            f"{self.display_name} streaming is not implemented until Phase 3B.",
            provider_key=self.provider_key,
        )

    def verify_connection(self, credential: str) -> None:
        raise AIVerificationUnavailableError(
            f"{self.display_name} connection verification is unavailable until its adapter is implemented.",
            provider_key=self.provider_key,
        )


def model(
    *,
    provider_key: str,
    model_id: str,
    display_name: str,
    description: str,
    max_context_tokens: int,
    max_output_tokens: int,
    is_preview: bool = False,
    streaming: bool = True,
    tools: bool = True,
    json_schema: bool = True,
    vision: bool = True,
) -> AIModelDescriptor:
    return AIModelDescriptor(
        provider_key=provider_key,
        model_id=model_id,
        display_name=display_name,
        description=description,
        is_preview=is_preview,
        capabilities=AIModelCapabilities(
            streaming=streaming,
            tools=tools,
            json_schema=json_schema,
            vision=vision,
            max_context_tokens=max_context_tokens,
            max_output_tokens=max_output_tokens,
        ),
    )


class GeminiAdapter(AIProviderAdapter):
    provider_key = "gemini"
    display_name = "Google Gemini"
    description = "Google Gemini through the Gemini API. Cloud-hosted only."
    credential_format_hint = "Paste a Google AI Studio / Gemini API key."
    models = (
        model(
            provider_key=provider_key,
            model_id="gemini-3.5-flash",
            display_name="Gemini 3.5 Flash",
            description="Fast frontier model for high-volume and agentic work.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-3.1-pro-preview",
            display_name="Gemini 3.1 Pro (preview)",
            description="Preview reasoning model for demanding workflows.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
            is_preview=True,
        ),
        model(
            provider_key=provider_key,
            model_id="gemini-3.1-flash-lite",
            display_name="Gemini 3.1 Flash-Lite",
            description="Low-latency model for lightweight, high-volume tasks.",
            max_context_tokens=1_048_576,
            max_output_tokens=65_536,
        ),
    )


class OpenAIAdapter(AIProviderAdapter):
    provider_key = "openai"
    display_name = "OpenAI"
    description = "OpenAI through the OpenAI API. Cloud-hosted only."
    credential_format_hint = "Paste an OpenAI API key."
    models = (
        model(
            provider_key=provider_key,
            model_id="gpt-6.2-astra",
            display_name="GPT-6.2 Astra",
            description="Frontier model for the hardest reasoning and agentic work.",
            max_context_tokens=1_050_000,
            max_output_tokens=128_000,
        ),
        model(
            provider_key=provider_key,
            model_id="gpt-6.2-sol",
            display_name="GPT-6.2 Sol",
            description="Balanced model for everyday professional work.",
            max_context_tokens=1_050_000,
            max_output_tokens=128_000,
        ),
        model(
            provider_key=provider_key,
            model_id="gpt-6.1-terra",
            display_name="GPT-6.1 Terra",
            description="Efficient model for visual reasoning and clear writing.",
            max_context_tokens=1_050_000,
            max_output_tokens=128_000,
        ),
        model(
            provider_key=provider_key,
            model_id="gpt-6-luna",
            display_name="GPT-6 Luna",
            description="Efficient model for focused, high-volume tasks.",
            max_context_tokens=1_050_000,
            max_output_tokens=128_000,
        ),
    )


class AnthropicAdapter(AIProviderAdapter):
    provider_key = "anthropic"
    display_name = "Anthropic Claude"
    description = "Anthropic Claude through the Claude API. Cloud-hosted only."
    credential_format_hint = "Paste an Anthropic API key."
    models = (
        model(
            provider_key=provider_key,
            model_id="claude-fable-5-2",
            display_name="Claude Fable 5.2",
            description="Anthropic's most capable model for demanding technical work.",
            max_context_tokens=1_000_000,
            max_output_tokens=128_000,
        ),
        model(
            provider_key=provider_key,
            model_id="claude-opus-5-5",
            display_name="Claude Opus 5.5",
            description="Long-running reasoning and knowledge-work model.",
            max_context_tokens=1_000_000,
            max_output_tokens=128_000,
        ),
        model(
            provider_key=provider_key,
            model_id="claude-sonnet-5-5",
            display_name="Claude Sonnet 5.5",
            description="Balanced speed and intelligence for most workloads.",
            max_context_tokens=1_000_000,
            max_output_tokens=128_000,
        ),
        model(
            provider_key=provider_key,
            model_id="claude-haiku-5-5",
            display_name="Claude Haiku 5.5",
            description="Fast model for classification, extraction and routing.",
            max_context_tokens=1_000_000,
            max_output_tokens=128_000,
        ),
    )
