"""Settings loaded from environment variables (.env locally, st.secrets on Streamlit Cloud)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

try:  # optional: load .env when running locally
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


@dataclass
class Settings:
    canvas_base_url: str = field(default_factory=lambda: _env("CANVAS_BASE_URL", "https://gatech.instructure.com"))
    canvas_token: str = field(default_factory=lambda: _env("CANVAS_API_TOKEN"))
    timezone: str = field(default_factory=lambda: _env("APP_TIMEZONE", "America/New_York"))

    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    nvidia_api_key: str = field(default_factory=lambda: _env("NVIDIA_API_KEY"))
    ollama_base_url: str = field(default_factory=lambda: _env("OLLAMA_BASE_URL"))  # e.g. http://localhost:11434/v1

    google_client_id: str = field(default_factory=lambda: _env("GOOGLE_CLIENT_ID"))
    google_client_secret: str = field(default_factory=lambda: _env("GOOGLE_CLIENT_SECRET"))
    app_url: str = field(default_factory=lambda: _env("APP_URL", "http://localhost:8501"))

    max_agent_steps: int = field(default_factory=lambda: int(_env("MAX_AGENT_STEPS", "8")))
    cache_ttl_seconds: int = field(default_factory=lambda: int(_env("CACHE_TTL_SECONDS", "300")))


def load_settings(overrides: dict | None = None) -> Settings:
    """Build Settings; `overrides` (e.g. from st.secrets) are copied into the environment first."""
    for key, value in (overrides or {}).items():
        if isinstance(value, (str, int, float)) and not os.getenv(key):
            os.environ[key] = str(value)
    return Settings()
