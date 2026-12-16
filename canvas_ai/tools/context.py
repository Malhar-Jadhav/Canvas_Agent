"""Everything a tool needs at run time, created once per user session."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..cache import TTLCache


@dataclass
class ToolContext:
    canvas: Any  # CanvasClient or DemoCanvasClient
    tz: str = "America/New_York"
    cache: TTLCache = field(default_factory=TTLCache)
    calendar: Any = None  # GoogleCalendar, set once the user connects
