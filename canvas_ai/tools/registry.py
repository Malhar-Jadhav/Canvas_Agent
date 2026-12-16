"""Tools are defined once (name, description, JSON schema) and converted to each provider's format."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

DATE_RANGE_PROPS = {
    "start_date": {"type": "string", "description": "Optional first day to include, YYYY-MM-DD (US Eastern). Defaults to today."},
    "end_date": {"type": "string", "description": "Optional last day to include, YYYY-MM-DD (inclusive). Defaults to 30 days after start."},
}


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    fn: Callable[..., Any]

    def to_openai(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.parameters}}

    def to_anthropic(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.parameters}


@dataclass
class ToolRegistry:
    tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, name: str, description: str, properties: dict | None = None,
                 required: list[str] | None = None) -> Callable:
        def deco(fn: Callable) -> Callable:
            schema = {"type": "object", "properties": properties or {}, "required": required or []}
            self.tools[name] = Tool(name, description, schema, fn)
            return fn
        return deco

    def get(self, name: str) -> Tool | None:
        return self.tools.get(name)

    def openai_schemas(self) -> list[dict]:
        return [t.to_openai() for t in self.tools.values()]

    def anthropic_schemas(self) -> list[dict]:
        return [t.to_anthropic() for t in self.tools.values()]


REGISTRY = ToolRegistry()
tool = REGISTRY.register
