"""Static provider registry.

Only cloud providers approved for Phase 3 are registered. LM Studio, Ollama and
other local inference runtimes are deliberately absent.
"""

from __future__ import annotations

from backend.app.ai.adapters import (
    AIProviderAdapter,
    GeminiAdapter,
)
from backend.app.ai.anthropic_adapter import AnthropicAdapter
from backend.app.ai.errors import AIUnsupportedProviderError
from backend.app.ai.openai_adapter import OpenAIAdapter


_ADAPTERS: dict[str, AIProviderAdapter] = {
    adapter.provider_key: adapter
    for adapter in (GeminiAdapter(), OpenAIAdapter(), AnthropicAdapter())
}
PROVIDER_ORDER = ("gemini", "openai", "anthropic")


def provider_keys() -> tuple[str, ...]:
    return PROVIDER_ORDER


def list_adapters() -> list[AIProviderAdapter]:
    return [_ADAPTERS[key] for key in PROVIDER_ORDER]


def get_adapter(provider_key: str) -> AIProviderAdapter:
    adapter = _ADAPTERS.get(str(provider_key or "").strip().lower())
    if adapter is None:
        raise AIUnsupportedProviderError(
            "Unsupported AI provider. Choose Gemini, OpenAI or Anthropic Claude.",
            provider_key=provider_key,
        )
    return adapter


def is_registered_provider(provider_key: str) -> bool:
    return str(provider_key or "").strip().lower() in _ADAPTERS
