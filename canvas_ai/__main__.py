"""Terminal chat: `python -m canvas_ai` (add --demo to use sample data)."""

from __future__ import annotations

import argparse
import logging

from .agent.loop import Agent
from .canvas.client import CanvasClient
from .canvas.demo import DemoCanvasClient
from .config import load_settings
from .llm import factory
from .tools import ToolContext


def main() -> None:
    parser = argparse.ArgumentParser(description="Canvas AI Agent (CLI)")
    parser.add_argument("--demo", action="store_true", help="use sample data instead of your Canvas account")
    parser.add_argument("--model", help="label substring, e.g. 'ollama', 'claude', 'groq'")
    parser.add_argument("-v", "--verbose", action="store_true", help="print tool-call traces")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(name)s %(message)s")

    s = load_settings()
    options = factory.available(s)
    if not options:
        raise SystemExit("No LLM configured. Set OPENAI_API_KEY, ANTHROPIC_API_KEY, GROQ_API_KEY, NVIDIA_API_KEY "
                         "or OLLAMA_BASE_URL in .env")
    option = next((o for o in options if args.model and args.model.lower() in o.label.lower()), options[0])
    canvas = DemoCanvasClient() if args.demo or not s.canvas_token else CanvasClient(s.canvas_base_url, s.canvas_token)
    agent = Agent(factory.build_with_fallback(option, s), ToolContext(canvas=canvas, tz=s.timezone),
                  max_steps=s.max_agent_steps)
    print(f"Canvas AI Agent - {option.label}{' (demo data)' if isinstance(canvas, DemoCanvasClient) else ''}. "
          "Ctrl+C to quit.")
    try:
        while True:
            q = input("\nYou: ").strip()
            if not q:
                continue
            r = agent.chat(q, on_tool=lambda name: print(f"  -> {name}"))
            print(f"\nAgent: {r.text}\n  [{r.usage.input_tokens} in / {r.usage.output_tokens} out tokens]")
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        canvas.close()


if __name__ == "__main__":
    main()
