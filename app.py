"""Streamlit chat UI. Run: streamlit run app.py"""

from __future__ import annotations

import logging

import streamlit as st

from canvas_ai.agent.loop import Agent
from canvas_ai.canvas.client import CanvasAuthError, CanvasClient
from canvas_ai.canvas.demo import DemoCanvasClient
from canvas_ai.config import load_settings
from canvas_ai.integrations import gcal
from canvas_ai.llm import factory
from canvas_ai.llm.base import ProviderError
from canvas_ai.tools import ToolContext

logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
st.set_page_config(page_title="Canvas AI Agent", page_icon="🎓", layout="wide")


def _secrets() -> dict:
    try:
        return dict(st.secrets)
    except Exception:  # no secrets.toml locally
        return {}


settings = load_settings(_secrets())
ss = st.session_state
ss.setdefault("messages", [])
ss.setdefault("agent_key", None)

# ── Google OAuth redirect lands here with ?code=... ──────────────────
code = st.query_params.get("code")
if code and "gcal_creds" not in ss:
    try:
        ss.gcal_creds = gcal.exchange_code(code, settings.google_client_id, settings.google_client_secret,
                                           settings.app_url)
        st.toast("Google Calendar connected")
    except Exception as exc:
        st.error(f"Google sign-in failed: {exc}")
    st.query_params.clear()

# ── Sidebar ──────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Settings")
    options = factory.available(settings)
    if not options:
        st.error("No LLM configured. Add an API key (or OLLAMA_BASE_URL) to .env or Streamlit secrets.")
        st.stop()
    option = options[[o.label for o in options].index(st.selectbox("Model", [o.label for o in options]))]

    st.subheader("Canvas account")
    demo = st.toggle("Demo mode (sample data)", value=not settings.canvas_token)
    token = ""
    if not demo:
        token = st.text_input("Canvas API token", type="password",
                              value=settings.canvas_token if settings.canvas_token and settings.app_url.startswith("http://localhost") else "",
                              help="Canvas → Account → Settings → New Access Token. Kept only in this browser session.")
        base_url = st.text_input("Canvas URL", value=settings.canvas_base_url)

    st.subheader("Google Calendar")
    if "gcal_creds" in ss:
        st.success("Connected")
    elif settings.google_client_id:
        st.link_button("Connect Google Calendar",
                       gcal.auth_url(settings.google_client_id, settings.google_client_secret, settings.app_url))
        st.caption("Opens Google sign-in; you'll come back to this app with the calendar connected.")
    else:
        st.caption("Set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET to enable calendar sync.")

    if st.button("Clear conversation"):
        ss.messages = []
        ss.agent_key = None
        st.rerun()

# ── Build (or reuse) the agent for this session ─────────────────────
if not demo and not token:
    st.info("Paste your Canvas API token in the sidebar, or switch on demo mode.")
    st.stop()

key = (option.label, demo, token[-6:] if token else "", "gcal_creds" in ss)
if ss.agent_key != key:
    try:
        canvas = DemoCanvasClient() if demo else CanvasClient(base_url, token)
    except CanvasAuthError as exc:
        st.error(str(exc))
        st.stop()
    calendar = gcal.GoogleCalendar(ss.gcal_creds) if "gcal_creds" in ss else None
    ctx = ToolContext(canvas=canvas, tz=settings.timezone, calendar=calendar)
    previous = ss.get("agent")
    ss.agent = Agent(factory.build_with_fallback(option, settings), ctx, max_steps=settings.max_agent_steps)
    if previous is not None and ss.messages:  # switching model mid-chat keeps the conversation
        ss.agent.history = previous.history
    ss.agent_key = key

agent: Agent = ss.agent

# ── Chat ─────────────────────────────────────────────────────────────
st.title("Canvas AI Agent")
st.caption("Ask about deadlines, assignments, announcements and course content." + (" · Demo data" if demo else ""))

for m in ss.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m.get("meta"):
            st.caption(m["meta"])

prompt = st.chat_input("What's due this week?")
if not ss.messages and not prompt:
    st.markdown("**Try:** *What's due this week?* · *Any new announcements?* · "
                "*Where's the lab 2 handout?* · *Add my deadlines to my calendar*")
if prompt:
    ss.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.status("Thinking...", expanded=False) as status:
            try:
                reply = agent.chat(prompt, on_tool=lambda name: status.write(f"Calling `{name}`"))
                status.update(label=f"Used {len(reply.tools_used)} tool call(s)", state="complete")
            except (ProviderError, CanvasAuthError) as exc:
                status.update(label="Error", state="error")
                st.error(str(exc))
                st.stop()
        st.markdown(reply.text)
        used = getattr(agent.provider, "last_used", option.label)
        meta = (f"{used} · {reply.usage.input_tokens:,} in / {reply.usage.output_tokens:,} out tokens · "
                f"session total {agent.total.input_tokens + agent.total.output_tokens:,}")
        st.caption(meta)
    ss.messages.append({"role": "assistant", "content": reply.text, "meta": meta})
