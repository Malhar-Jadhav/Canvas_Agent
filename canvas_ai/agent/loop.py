"""The agent loop: LLM -> tool calls (run in parallel) -> results -> LLM ... until a text answer."""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from ..llm.base import LLMResponse, ToolCall
from ..tools import REGISTRY, ToolContext, ToolRegistry
from .prompts import system_prompt

log = logging.getLogger(__name__)
trace = logging.getLogger("canvas_ai.trace")  # observability: one JSON line per tool call

MAX_RESULT_CHARS = 12_000
MAX_HISTORY_MESSAGES = 40
FINAL_NUDGE = ("\n\nYou have used all your tool calls for this question. Answer now using only the tool "
               "results above, and say plainly what you could not find.")


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    llm_calls: int = 0

    def add(self, r: LLMResponse) -> None:
        self.input_tokens += r.input_tokens
        self.output_tokens += r.output_tokens
        self.llm_calls += 1


@dataclass
class AgentReply:
    text: str
    tools_used: list[str] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


class Agent:
    def __init__(self, provider, ctx: ToolContext, registry: ToolRegistry = REGISTRY, max_steps: int = 8) -> None:
        self.provider, self.ctx, self.registry, self.max_steps = provider, ctx, registry, max_steps
        self.history: list[dict] = []
        self.total = Usage()

    def _run_tool(self, call: ToolCall) -> str:
        tool = self.registry.get(call.name)
        start = time.perf_counter()
        ok = True
        if tool is None:
            result: object = {"error": f"Unknown tool {call.name}"}
            ok = False
        else:
            try:
                result = tool.fn(self.ctx, **(call.arguments or {}))
            except TypeError as exc:
                result, ok = {"error": f"Bad arguments for {call.name}: {exc}"}, False
            except Exception as exc:  # surface the error to the model instead of crashing the chat
                log.exception("tool %s failed", call.name)
                result, ok = {"error": f"{type(exc).__name__}: {exc}"}, False
        text = json.dumps(result, default=str)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + '... [truncated]'
        trace.info(json.dumps({"tool": call.name, "args": call.arguments, "ok": ok,
                               "ms": round((time.perf_counter() - start) * 1000), "chars": len(text)}))
        return text

    def _trim(self) -> None:
        if len(self.history) <= MAX_HISTORY_MESSAGES:
            return
        cut = len(self.history) - MAX_HISTORY_MESSAGES
        # never start the window on a tool result or an assistant turn: start on a user message
        while cut < len(self.history) and self.history[cut]["role"] != "user":
            cut += 1
        self.history = self.history[cut:]

    def chat(self, user_message: str, on_tool: Callable[[str], None] | None = None) -> AgentReply:
        self.history.append({"role": "user", "content": user_message})
        self._trim()
        reply = AgentReply(text="")
        system = system_prompt(self.ctx.tz)
        tools = list(self.registry.tools.values())
        for _ in range(self.max_steps):
            resp = self.provider.chat(system, self.history, tools)
            reply.usage.add(resp)
            self.total.add(resp)
            self.history.append({"role": "assistant", "content": resp.text, "tool_calls": resp.tool_calls})
            if not resp.tool_calls:
                reply.text = resp.text
                return reply
            for c in resp.tool_calls:
                reply.tools_used.append(c.name)
                if on_tool:
                    on_tool(c.name)
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(self._run_tool, resp.tool_calls))
            for c, r in zip(resp.tool_calls, results, strict=True):
                self.history.append({"role": "tool", "tool_call_id": c.id, "name": c.name, "content": r})
        # Step cap reached: ask for a final answer from what was gathered, with tools disabled.
        resp = self.provider.chat(system + FINAL_NUDGE, self.history, [])
        reply.usage.add(resp)
        self.total.add(resp)
        reply.text = resp.text or "I couldn't finish that within the tool-call limit. Try a narrower question."
        self.history.append({"role": "assistant", "content": reply.text, "tool_calls": []})
        return reply

    def reset(self) -> None:
        self.history.clear()
