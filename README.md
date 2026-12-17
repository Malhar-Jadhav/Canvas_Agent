# Canvas AI Agent

An agentic assistant for **Canvas LMS**. Ask in plain English ("What's due this week?", "Where's the lab 2 handout?",
"Add my deadlines to my calendar") and an LLM answers by calling tools that query the Canvas REST API, then syncs
deadlines to **Google Calendar**.

- **Multi-provider tool calling:** OpenAI, Anthropic, Groq, and open-weight **NVIDIA Nemotron** (Ollama locally,
  NVIDIA's hosted API in the live app), all behind one tool registry. Automatic fallback when a provider rate-limits.
- **Read-only and private by design:** each user brings their own Canvas token (kept only in their session), and
  grades and scores are never fetched.
- **Calendar sync without duplicates:** each event is tagged with the Canvas assignment id, so re-syncing updates
  events whose due date moved.
- **Demo mode** with sample data, so anyone can try it without a Canvas account.

## Architecture

```
Streamlit chat UI  ──>  Agent loop (≤ 8 steps, parallel tool calls, token meter, JSON traces)
                           │                               │
                 LLM providers                       Tool registry (8 tools)
   OpenAI · Anthropic · Groq · NVIDIA · Ollama        │                 │
                                              Canvas REST API   Google Calendar API
```

| Tool | What it answers |
| --- | --- |
| `list_courses` | "What am I taking?" (current or past terms) |
| `get_deadlines` | "What's due this week?", "What was due in CS 6222 last month?" |
| `get_assignment_detail` | "What does HW4 ask for?" |
| `get_submission_status` | "Did I submit Project 1?" (status only, no grades) |
| `list_announcements` | "Any new announcements?" |
| `search_course_content` | "Where's the lab 2 handout?", "What's the late policy?" |
| `add_deadlines_to_calendar` | "Put my deadlines on my calendar" |
| `refresh_cache` | "That looks stale" |

## Run locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # add at least one LLM key, or OLLAMA_BASE_URL
streamlit run app.py          # web UI
python -m canvas_ai --demo    # terminal chat with sample data
pytest -q                     # tests
```

**Free local model:** install [Ollama](https://ollama.com), run `ollama pull nemotron-mini`, and set
`OLLAMA_BASE_URL=http://localhost:11434/v1`.

## Deploy (Streamlit Community Cloud)

1. New app → this repo → `app.py`.
2. Add secrets (same names as `.env.example`), e.g. `NVIDIA_API_KEY`, `GROQ_API_KEY`, `GOOGLE_CLIENT_ID`,
   `GOOGLE_CLIENT_SECRET`, and `APP_URL` = your `*.streamlit.app` URL. Do **not** add a Canvas token: users paste their own.
3. In Google Cloud Console, add the same `APP_URL` as an authorized redirect URI.

## Project layout

```
app.py                      Streamlit UI
canvas_ai/
  config.py                 settings from .env / st.secrets
  dates.py                  "this week" etc. in US Eastern time
  canvas/client.py          httpx client: Link pagination, 429/5xx retries
  canvas/models.py          pydantic models (no grade fields)
  canvas/demo.py            sample data for demo mode and tests
  tools/                    tool registry + Canvas and calendar tools
  llm/                      OpenAI-compatible + Anthropic adapters, model catalog, fallback
  agent/                    tool-calling loop and system prompt
  integrations/gcal.py      Google OAuth + event sync
tests/                      pytest + respx
```

## Roadmap

RAG over course files with citations · evaluation harness (tool-choice accuracy, latency, cost per provider) ·
daily digest of upcoming deadlines · MCP server exposing the same tools.
