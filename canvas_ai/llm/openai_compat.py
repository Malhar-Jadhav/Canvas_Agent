"""One adapter for every OpenAI-compatible API: OpenAI, Groq, NVIDIA (build.nvidia.com) and local Ollama."""

from __future__ import annotations

import json
import logging

from .base import LLMResponse, ProviderError, ToolCall

log = logging.getLogger(__name__)


def to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            msg: dict = {"role": "assistant", "content": m.get("content") or None}
            if m.get("tool_calls"):
                msg["tool_calls"] = [{"id": tc.id, "type": "function",
                                      "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)}}
                                     for tc in m["tool_calls"]]
            out.append(msg)
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return out


class OpenAICompatProvider:
    def __init__(self, label: str, model: str, api_key: str, base_url: str | None = None,
                 client=None, temperature: float = 0.2) -> None:
        self.label, self.model, self.temperature = label, model, temperature
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key or "not-needed", base_url=base_url, timeout=60, max_retries=1)
        self._client = client

    def chat(self, system: str, messages: list[dict], tools: list) -> LLMResponse:
        import openai

        try:
            resp = self._client.chat.completions.create(
                model=self.model, messages=to_openai_messages(system, messages),
                tools=[t.to_openai() for t in tools] or None, temperature=self.temperature)
        except (openai.RateLimitError, openai.APITimeoutError, openai.APIConnectionError,
                openai.InternalServerError) as exc:
            raise ProviderError(f"{self.label}: {exc}") from exc
        except openai.APIStatusError as exc:
            if exc.status_code in (404, 410):
                raise ProviderError(f"{self.label}: model '{self.model}' was not found or has been retired "
                                    f"(HTTP {exc.status_code}). Set the right model id in .env "
                                    "(e.g. NVIDIA_MODEL=...) and restart.") from exc
            if exc.status_code in (401, 403):
                raise ProviderError(f"{self.label}: the API key was rejected (HTTP {exc.status_code}). "
                                    "Check the key in .env.") from exc
            raise
        choice = resp.choices[0].message
        calls = []
        for tc in choice.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))
        usage = getattr(resp, "usage", None)
        return LLMResponse(text=choice.content or "", tool_calls=calls, model=self.model,
                           input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                           output_tokens=getattr(usage, "completion_tokens", 0) or 0)
