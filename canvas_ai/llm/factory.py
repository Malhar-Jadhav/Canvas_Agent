"""Model catalog + provider construction + automatic fallback.

Model ids change often: override any of them with the env vars shown (e.g. OPENAI_MODEL=...).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from ..config import Settings
from .anthropic_provider import AnthropicProvider
from .base import LLMResponse, ProviderError
from .openai_compat import OpenAICompatProvider

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelOption:
    label: str
    kind: str  # openai | anthropic | groq | nvidia | ollama
    model: str


def catalog() -> list[ModelOption]:
    e = os.getenv
    return [
        ModelOption("OpenAI GPT (mini)", "openai", e("OPENAI_MODEL", "gpt-4.1-mini")),
        ModelOption("Claude Haiku", "anthropic", e("ANTHROPIC_MODEL", "claude-haiku-5-5")),
        ModelOption("Claude Sonnet", "anthropic", e("ANTHROPIC_MODEL_LARGE", "claude-sonnet-5-5")),
        ModelOption("Groq Llama 3.3 70B", "groq", e("GROQ_MODEL", "llama-3.3-70b-versatile")),
        ModelOption("NVIDIA Nemotron (hosted, free tier)", "nvidia",
                    e("NVIDIA_MODEL", "nvidia/llama-3.3-nemotron-super-49b-v1")),
        ModelOption("Nemotron via Ollama (local)", "ollama", e("OLLAMA_MODEL", "nemotron-mini")),
    ]


def available(settings: Settings) -> list[ModelOption]:
    keys = {"openai": settings.openai_api_key, "anthropic": settings.anthropic_api_key,
            "groq": settings.groq_api_key, "nvidia": settings.nvidia_api_key, "ollama": settings.ollama_base_url}
    return [m for m in catalog() if keys[m.kind]]


def build(option: ModelOption, settings: Settings):
    if option.kind == "anthropic":
        return AnthropicProvider(option.label, option.model, settings.anthropic_api_key)
    base_urls = {"openai": None, "groq": "https://api.groq.com/openai/v1",
                 "nvidia": "https://integrate.api.nvidia.com/v1", "ollama": settings.ollama_base_url}
    keys = {"openai": settings.openai_api_key, "groq": settings.groq_api_key,
            "nvidia": settings.nvidia_api_key, "ollama": "ollama"}
    return OpenAICompatProvider(option.label, option.model, keys[option.kind], base_urls[option.kind])


class FallbackProvider:
    """Tries the chosen provider first; on rate limits/outages moves to the next configured one."""

    def __init__(self, providers: list) -> None:
        if not providers:
            raise ValueError("No LLM provider configured. Add at least one API key (or OLLAMA_BASE_URL).")
        self.providers = providers
        self.label, self.model = providers[0].label, providers[0].model
        self.last_used = self.label

    def chat(self, system: str, messages: list[dict], tools: list) -> LLMResponse:
        errors = []
        for p in self.providers:
            try:
                resp = p.chat(system, messages, tools)
                self.last_used = p.label
                return resp
            except ProviderError as exc:
                log.warning("provider failed, falling back: %s", exc)
                errors.append(str(exc))
        raise ProviderError("All providers failed: " + " | ".join(errors))


def build_with_fallback(primary: ModelOption, settings: Settings) -> FallbackProvider:
    others = [m for m in available(settings) if m != primary and m.kind != primary.kind]
    return FallbackProvider([build(primary, settings)] + [build(m, settings) for m in others[:2]])
