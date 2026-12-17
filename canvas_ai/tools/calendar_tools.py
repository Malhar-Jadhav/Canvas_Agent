"""Calendar tool: the only tool that writes anything, and only to the user's own calendar."""

from __future__ import annotations

from .canvas_tools import COURSE_FILTER_PROPS, deadline_items
from .context import ToolContext
from .registry import DATE_RANGE_PROPS, tool


@tool("add_deadlines_to_calendar",
      "Add or update upcoming deadlines as Google Calendar events with reminders. Re-running is safe: existing "
      "events are updated if the due date moved, never duplicated. Optional course and date filters.",
      {**COURSE_FILTER_PROPS, **DATE_RANGE_PROPS})
def add_deadlines_to_calendar(ctx: ToolContext, course_id=None, course_name=None, start_date=None, end_date=None):
    if ctx.calendar is None:
        return {"error": "Google Calendar is not connected. Ask the user to click 'Connect Google Calendar' in the sidebar."}
    items = deadline_items(ctx, course_id, course_name, start_date, end_date, allow_past=False)
    if not items:
        return {"created": 0, "updated": 0, "unchanged": 0, "note": "No deadlines in that window."}
    return {**ctx.calendar.sync(items, ctx.tz), "deadlines": len(items)}
