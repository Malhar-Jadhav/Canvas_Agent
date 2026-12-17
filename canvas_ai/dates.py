"""Date helpers: everything is resolved in the app's timezone (US Eastern by default)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

DEFAULT_WINDOW_DAYS = 30


def now(tz: str = "America/New_York") -> datetime:
    return datetime.now(ZoneInfo(tz))


def parse_date(value: object) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def resolve_range(start: object = None, end: object = None, tz: str = "America/New_York",
                  today: date | None = None, allow_past: bool = True) -> tuple[datetime, datetime]:
    """Return an inclusive [start 00:00, end 23:59:59] window as tz-aware datetimes.

    Defaults: today .. today + 30 days. With allow_past=False (calendar sync) a start in the
    past is clamped to today.
    """
    zone = ZoneInfo(tz)
    today = today or now(tz).date()
    s = parse_date(start) or today
    if not allow_past:
        s = max(s, today)
    e = parse_date(end) or (s + timedelta(days=DEFAULT_WINDOW_DAYS))
    if e < s:
        e = s
    return (datetime.combine(s, datetime.min.time(), zone),
            datetime.combine(e, datetime.max.time().replace(microsecond=0), zone))


def date_reference(tz: str = "America/New_York", today: date | None = None) -> str:
    """Ready-made ranges for the system prompt so the model maps phrases to dates correctly."""
    today = today or now(tz).date()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    next_mon = monday + timedelta(days=7)
    fmt = date.isoformat
    return "\n".join([
        f"- today: {fmt(today)} ({today.strftime('%A')})",
        f"- tomorrow: {fmt(today + timedelta(days=1))}",
        f"- this week: {fmt(today)} to {fmt(sunday)}",
        f"- next week: {fmt(next_mon)} to {fmt(next_mon + timedelta(days=6))}",
        f"- next 7 days: {fmt(today)} to {fmt(today + timedelta(days=7))}",
        f"- last week: {fmt(monday - timedelta(days=7))} to {fmt(monday - timedelta(days=1))}",
        f"- last 30 days: {fmt(today - timedelta(days=30))} to {fmt(today)}",
        f"- this month: {fmt(today)} to {fmt((today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))}",
    ])


def to_local(dt: datetime | None, tz: str = "America/New_York") -> datetime | None:
    return dt.astimezone(ZoneInfo(tz)) if dt else None


def friendly(dt: datetime | None, tz: str = "America/New_York") -> str | None:
    local = to_local(dt, tz)
    return local.strftime("%a %b %d, %I:%M %p %Z") if local else None
