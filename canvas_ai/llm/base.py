"""Provider-neutral types. Conversation history uses this neutral shape:

  {"role": "user", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [ToolCall, ...]}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


class ProviderError(RuntimeError):
    """Raised for errors worth falling back on (rate limits, timeouts, 5xx)."""


class Provider(Protocol):
    label: str
    model: str

    def chat(self, system: str, messages: list[dict], tools: list) -> LLMResponse: ...
