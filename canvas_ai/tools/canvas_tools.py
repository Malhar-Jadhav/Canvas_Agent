"""Canvas tools the LLM can call. All are read-only; none expose grades or scores."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from .. import dates
from ..canvas.models import Assignment, Course
from .context import ToolContext
from .registry import DATE_RANGE_PROPS, tool

COURSE_FILTER_PROPS = {
    "course_id": {"type": "integer", "description": "Optional Canvas course ID."},
    "course_name": {"type": "string", "description": "Optional partial course name or code, e.g. 'ECE 564'."},
}


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def courses(ctx: ToolContext, include_past: bool = False) -> list[Course]:
    return ctx.cache.get_or_set(ctx.cache.key("courses", include_past),
                                lambda: ctx.canvas.list_courses(include_past=include_past))


def match_courses(ctx: ToolContext, course_id: int | None = None, course_name: str | None = None,
                  include_past: bool = False) -> list[Course]:
    """A named course is looked up across past terms too, so 'CS 6222' is found after the semester ends."""
    if course_id or course_name:
        pool = courses(ctx, include_past=True)
        if course_id:
            return [c for c in pool if c.id == int(course_id)]
        n = _norm(course_name)
        return [c for c in pool if n in _norm(c.name) or n in _norm(c.course_code)]
    return courses(ctx, include_past=include_past)


def _assignments(ctx: ToolContext, course_id: int, bucket: str | None) -> list[Assignment]:
    return ctx.cache.get_or_set(ctx.cache.key("assignments", course_id, bucket),
                                lambda: ctx.canvas.list_assignments(course_id, bucket=bucket))


def _overlaps(course: Course, start, end) -> bool:
    """Skip courses whose term clearly ended before (or starts after) the window."""
    if course.term_end and course.term_end < start:
        return False
    if course.term_start and course.term_start > end:
        return False
    return True


def deadline_items(ctx: ToolContext, course_id=None, course_name=None, start_date=None, end_date=None,
                   allow_past: bool = True) -> list[dict]:
    """Assignments due in [start, end]. Shared by the deadlines tool and (future-only) calendar tool."""
    start, end = dates.resolve_range(start_date, end_date, ctx.tz, allow_past=allow_past)
    past_window = start < dates.now(ctx.tz)
    bucket = None if past_window else "upcoming"
    selected = match_courses(ctx, course_id, course_name, include_past=past_window)
    if not (course_id or course_name):
        selected = [c for c in selected if _overlaps(c, start, end)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        per_course = list(pool.map(lambda c: (c, _assignments(ctx, c.id, bucket)), selected))
    items = []
    for course, rows in per_course:
        for a in rows:
            if a.due_at and start <= a.due_at <= end:
                items.append({"course": course.name, "course_id": course.id, "id": a.id, "name": a.name,
                              "type": a.kind, "due_at": a.due_at.isoformat(),
                              "due": dates.friendly(a.due_at, ctx.tz), "points": a.points_possible,
                              "submitted": a.submitted, "url": a.html_url})
    return sorted(items, key=lambda i: i["due_at"])


@tool("list_courses", "List the user's Canvas courses (id, name, code, term, and their role: student, ta, "
      "teacher...). Set include_past=true to also list courses from earlier semesters.",
      {"include_past": {"type": "boolean", "description": "Also include completed courses from past terms."}})
def list_courses(ctx: ToolContext, include_past: bool = False) -> list[dict]:
    return [c.model_dump(mode="json") for c in courses(ctx, include_past=bool(include_past))]


@tool("get_deadlines",
      "Assignments, quizzes and discussions due in a date window: past OR future. Defaults to the next 30 days. "
      "For questions about earlier weeks or a finished semester, pass start_date/end_date in the past. "
      "Leave course filters empty to search every course (past terms are included automatically for past "
      "windows). Returns name, course, type, due time, points, submitted flag and link.",
      {**COURSE_FILTER_PROPS, **DATE_RANGE_PROPS})
def get_deadlines(ctx: ToolContext, course_id=None, course_name=None, start_date=None, end_date=None):
    items = deadline_items(ctx, course_id, course_name, start_date, end_date)
    if not items and course_name and not match_courses(ctx, None, course_name):
        return {"error": f"No course (current or past) matches '{course_name}'.",
                "courses": [c.name for c in courses(ctx, include_past=True)]}
    start, end = dates.resolve_range(start_date, end_date, ctx.tz)
    return {"window": f"{start.date()} to {end.date()}", "count": len(items), "items": items}


@tool("get_assignment_detail", "Full description, due date and link for one assignment.",
      {"course_id": {"type": "integer"}, "assignment_id": {"type": "integer"}}, ["course_id", "assignment_id"])
def get_assignment_detail(ctx: ToolContext, course_id: int, assignment_id: int) -> dict:
    a = ctx.canvas.get_assignment(int(course_id), int(assignment_id))
    out = a.model_dump(mode="json")
    out["due"] = dates.friendly(a.due_at, ctx.tz)
    return out


@tool("get_submission_status",
      "Whether the student has submitted an assignment, when, and if it is late or missing. Does not return grades.",
      {"course_id": {"type": "integer"}, "assignment_id": {"type": "integer"}}, ["course_id", "assignment_id"])
def get_submission_status(ctx: ToolContext, course_id: int, assignment_id: int) -> dict:
    return ctx.canvas.get_submission_status(int(course_id), int(assignment_id)).model_dump(mode="json")


@tool("list_announcements", "Recent course announcements. Leave course filters empty for all courses.",
      {**COURSE_FILTER_PROPS,
       "days_back": {"type": "integer", "description": "How many days back to look (default 14, max 60)."}})
def list_announcements(ctx: ToolContext, course_id=None, course_name=None, days_back: int = 14) -> dict:
    selected = match_courses(ctx, course_id, course_name)
    if not selected:
        return {"count": 0, "items": []}
    days = max(1, min(int(days_back or 14), 60))
    since = (dates.now(ctx.tz) - timedelta(days=days)).date().isoformat()
    names = {c.id: c.name for c in selected}
    rows = ctx.canvas.list_announcements(list(names), since)
    items = [{**a.model_dump(mode="json"), "course": names.get(a.course_id)} for a in rows]
    return {"count": len(items), "items": items}


@tool("search_course_content",
      "Find course material (pages, files, module items, syllabus text) matching a keyword, e.g. 'lab 2' or 'late policy'.",
      {**COURSE_FILTER_PROPS, "query": {"type": "string", "description": "Keyword to search for."}}, ["query"])
def search_course_content(ctx: ToolContext, query: str, course_id=None, course_name=None) -> dict:
    selected = match_courses(ctx, course_id, course_name)[:6]
    results = []
    for c in selected:
        for hit in ctx.canvas.search_content(c.id, query):
            results.append({"course": c.name, **hit.model_dump()})
    return {"count": len(results), "items": results[:30]}


@tool("refresh_cache", "Clear cached Canvas data when the user says results look stale.")
def refresh_cache(ctx: ToolContext) -> dict:
    ctx.cache.clear()
    return {"ok": True}
