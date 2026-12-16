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


def courses(ctx: ToolContext) -> list[Course]:
    return ctx.cache.get_or_set("courses", ctx.canvas.list_courses)


def match_courses(ctx: ToolContext, course_id: int | None = None, course_name: str | None = None) -> list[Course]:
    all_courses = courses(ctx)
    if course_id:
        return [c for c in all_courses if c.id == int(course_id)]
    if course_name:
        n = _norm(course_name)
        return [c for c in all_courses if n in _norm(c.name) or n in _norm(c.course_code)]
    return all_courses


def _assignments(ctx: ToolContext, course_id: int) -> list[Assignment]:
    return ctx.cache.get_or_set(ctx.cache.key("assignments", course_id),
                                lambda: ctx.canvas.list_assignments(course_id))


def upcoming_items(ctx: ToolContext, course_id=None, course_name=None, start_date=None, end_date=None) -> list[dict]:
    """Shared by the deadlines tool and the calendar tool."""
    start, end = dates.resolve_range(start_date, end_date, ctx.tz)
    selected = match_courses(ctx, course_id, course_name)
    with ThreadPoolExecutor(max_workers=6) as pool:
        per_course = list(pool.map(lambda c: (c, _assignments(ctx, c.id)), selected))
    items = []
    for course, rows in per_course:
        for a in rows:
            if a.due_at and start <= a.due_at <= end:
                items.append({"course": course.name, "course_id": course.id, "id": a.id, "name": a.name,
                              "type": a.kind, "due_at": a.due_at.isoformat(),
                              "due": dates.friendly(a.due_at, ctx.tz), "points": a.points_possible,
                              "submitted": a.submitted, "url": a.html_url})
    return sorted(items, key=lambda i: i["due_at"])


@tool("list_courses", "List the student's active Canvas courses (id, name, code, term).")
def list_courses(ctx: ToolContext) -> list[dict]:
    return [c.model_dump() for c in courses(ctx)]


@tool("get_upcoming_deadlines",
      "Upcoming assignments, quizzes and discussions with due dates in a window. Leave the course filters "
      "empty to search every course. Returns name, type, due time, points, submitted flag and link.",
      {**COURSE_FILTER_PROPS, **DATE_RANGE_PROPS})
def get_upcoming_deadlines(ctx: ToolContext, course_id=None, course_name=None, start_date=None, end_date=None):
    items = upcoming_items(ctx, course_id, course_name, start_date, end_date)
    if not items and course_name and not match_courses(ctx, None, course_name):
        return {"error": f"No active course matches '{course_name}'.",
                "courses": [c.name for c in courses(ctx)]}
    return {"count": len(items), "items": items}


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
