"""Anthropic Messages API adapter."""

from __future__ import annotations

from .base import LLMResponse, ProviderError, ToolCall


def to_anthropic_messages(messages: list[dict]) -> list[dict]:
    """Neutral history -> Anthropic: tool results are grouped into one user turn of tool_result blocks."""
    out: list[dict] = []
    for m in messages:
        if m["role"] == "assistant":
            blocks: list[dict] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m.get("tool_calls") or []:
                blocks.append({"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments})
            out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": ""}]})
        elif m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return out


class AnthropicProvider:
    def __init__(self, label: str, model: str, api_key: str, client=None, max_tokens: int = 2048) -> None:
        self.label, self.model, self.max_tokens = label, model, max_tokens
        if client is None:
            import anthropic

            client = anthropic.Anthropic(api_key=api_key, timeout=60, max_retries=1)
        self._client = client

    def chat(self, system: str, messages: list[dict], tools: list) -> LLMResponse:
        import anthropic

        try:
            kwargs = {"tools": [t.to_anthropic() for t in tools]} if tools else {}
            resp = self._client.messages.create(model=self.model, max_tokens=self.max_tokens, system=system,
                                                messages=to_anthropic_messages(messages), **kwargs)
        except (anthropic.RateLimitError, anthropic.APITimeoutError, anthropic.APIConnectionError,
                anthropic.InternalServerError) as exc:
            raise ProviderError(f"{self.label}: {exc}") from exc
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(id=b.id, name=b.name, arguments=dict(b.input)) for b in resp.content if b.type == "tool_use"]
        return LLMResponse(text=text, tool_calls=calls, model=self.model,
                           input_tokens=resp.usage.input_tokens, output_tokens=resp.usage.output_tokens)
