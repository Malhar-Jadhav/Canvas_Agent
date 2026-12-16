import json
from datetime import date

from canvas_ai import dates
from canvas_ai.agent.loop import Agent
from canvas_ai.canvas.demo import DemoCanvasClient
from canvas_ai.llm.anthropic_provider import to_anthropic_messages
from canvas_ai.llm.base import LLMResponse, ProviderError, ToolCall
from canvas_ai.llm.factory import FallbackProvider
from canvas_ai.llm.openai_compat import to_openai_messages
from canvas_ai.tools import REGISTRY, ToolContext


def ctx():
    return ToolContext(canvas=DemoCanvasClient())


class ScriptedProvider:
    label = model = "scripted"

    def __init__(self, responses):
        self.responses = list(responses)
        self.seen = []

    def chat(self, system, messages, tools):
        self.seen.append([dict(m) for m in messages])
        return self.responses.pop(0)


def test_every_tool_has_valid_schemas():
    names = set(REGISTRY.tools)
    assert {"list_courses", "get_upcoming_deadlines", "add_deadlines_to_calendar", "search_course_content"} <= names
    assert not any("grade" in n for n in names)
    for t in REGISTRY.tools.values():
        assert t.to_openai()["function"]["parameters"]["type"] == "object"
        assert t.to_anthropic()["input_schema"]["type"] == "object"


def test_deadlines_filter_by_course_name_and_window():
    out = REGISTRY.get("get_upcoming_deadlines").fn(ctx(), course_name="ece564")
    assert out["count"] == 3 and all(i["course"].startswith("ECE 564") for i in out["items"])
    week = REGISTRY.get("get_upcoming_deadlines").fn(ctx(), end_date=dates.now().date().isoformat())
    assert week["count"] == 0


def test_unknown_course_lists_options():
    out = REGISTRY.get("get_upcoming_deadlines").fn(ctx(), course_name="history")
    assert "error" in out and len(out["courses"]) == 2


def test_calendar_tool_without_connection():
    assert "error" in REGISTRY.get("add_deadlines_to_calendar").fn(ctx())


def test_agent_runs_tools_then_answers():
    provider = ScriptedProvider([
        LLMResponse(tool_calls=[ToolCall("c1", "list_courses", {}),
                                ToolCall("c2", "get_upcoming_deadlines", {"course_name": "CSC 591"})],
                    input_tokens=10, output_tokens=5),
        LLMResponse(text="You have Lab 2 due.", input_tokens=20, output_tokens=7),
    ])
    agent = Agent(provider, ctx())
    reply = agent.chat("what's due?")
    assert reply.text == "You have Lab 2 due."
    assert reply.tools_used == ["list_courses", "get_upcoming_deadlines"]
    assert reply.usage.input_tokens == 30 and reply.usage.llm_calls == 2
    tool_msgs = [m for m in agent.history if m["role"] == "tool"]
    assert len(tool_msgs) == 2 and "Lab 2" in tool_msgs[1]["content"]


def test_agent_reports_tool_errors_to_model():
    provider = ScriptedProvider([LLMResponse(tool_calls=[ToolCall("c1", "nope", {})]), LLMResponse(text="ok")])
    agent = Agent(provider, ctx())
    agent.chat("hi")
    assert "Unknown tool" in json.loads(agent.history[2]["content"])["error"]


def test_agent_step_limit():
    loop = [LLMResponse(tool_calls=[ToolCall(f"c{i}", "list_courses", {})]) for i in range(3)]
    agent = Agent(ScriptedProvider(loop), ctx(), max_steps=3)
    assert "step limit" in agent.chat("loop").text


def test_fallback_provider():
    class Down:
        label = model = "down"

        def chat(self, *a):
            raise ProviderError("429")

    fp = FallbackProvider([Down(), ScriptedProvider([LLMResponse(text="hi")])])
    assert fp.chat("s", [], []).text == "hi" and fp.last_used == "scripted"


def test_message_conversion_round_trip():
    hist = [{"role": "user", "content": "q"},
            {"role": "assistant", "content": "", "tool_calls": [ToolCall("t1", "a", {}), ToolCall("t2", "b", {"x": 1})]},
            {"role": "tool", "tool_call_id": "t1", "name": "a", "content": "1"},
            {"role": "tool", "tool_call_id": "t2", "name": "b", "content": "2"}]
    anth = to_anthropic_messages(hist)
    assert [m["role"] for m in anth] == ["user", "assistant", "user"]
    assert len(anth[2]["content"]) == 2
    oai = to_openai_messages("sys", hist)
    assert oai[0]["role"] == "system" and oai[2]["tool_calls"][1]["function"]["arguments"] == '{"x": 1}'


def test_resolve_range_clamps_past_start():
    s, e = dates.resolve_range("2020-01-01", None, today=date(2026, 12, 16))
    assert s.date() == date(2026, 12, 16) and e.date() == date(2027, 1, 15)
