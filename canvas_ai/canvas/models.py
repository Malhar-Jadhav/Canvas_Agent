"""Pydantic models for the Canvas objects the agent uses. Grades and scores are deliberately not modelled."""

from __future__ import annotations

import html
import re
from datetime import datetime

from pydantic import BaseModel


def strip_html(text: str | None, limit: int = 1500) -> str:
    if not text:
        return ""
    plain = re.sub(r"<[^>]+>", " ", text)
    plain = re.sub(r"\s+", " ", html.unescape(plain)).strip()
    return plain[:limit] + ("..." if len(plain) > limit else "")


def _roles(course: dict) -> str:
    """Canvas lists the caller's enrollments on each course, e.g. [{"type": "ta"}]."""
    types = []
    for e in course.get("enrollments") or []:
        t = (e.get("type") or "").lower().removesuffix("enrollment")
        if t and t not in types:
            types.append(t)
    return ", ".join(types) or "student"


class Course(BaseModel):
    id: int
    name: str
    course_code: str = ""
    term: str | None = None
    term_start: datetime | None = None
    term_end: datetime | None = None
    past: bool = False  # enrollment completed (e.g. last semester)
    role: str = "student"  # the user's role(s) in this course: student, ta, teacher, designer, observer

    @classmethod
    def from_api(cls, d: dict, past: bool = False) -> Course:
        term = d.get("term") or {}
        return cls(id=d["id"], name=d.get("name") or d.get("course_code") or str(d["id"]),
                   course_code=d.get("course_code") or "", term=term.get("name"),
                   term_start=term.get("start_at") or d.get("start_at"),
                   term_end=term.get("end_at") or d.get("end_at"), past=past, role=_roles(d))


class Assignment(BaseModel):
    id: int
    course_id: int
    name: str
    due_at: datetime | None = None
    points_possible: float | None = None
    html_url: str | None = None
    kind: str = "assignment"  # "assignment" | "quiz" | "discussion"
    submitted: bool = False
    description: str = ""

    @classmethod
    def from_api(cls, d: dict) -> Assignment:
        types = d.get("submission_types") or []
        if d.get("quiz_id") or d.get("is_quiz_assignment") or "online_quiz" in types:
            kind = "quiz"
        elif "discussion_topic" in types:
            kind = "discussion"
        else:
            kind = "assignment"
        sub = d.get("submission") or {}
        submitted = bool(sub.get("submitted_at")) or sub.get("workflow_state") in {"submitted", "graded", "pending_review"}
        return cls(id=d["id"], course_id=d["course_id"], name=d.get("name", ""), due_at=d.get("due_at"),
                   points_possible=d.get("points_possible"), html_url=d.get("html_url"), kind=kind,
                   submitted=submitted, description=strip_html(d.get("description")))


class SubmissionStatus(BaseModel):
    """Submission state only: score, grade and grader comments are intentionally excluded."""

    assignment_id: int
    state: str
    submitted_at: datetime | None = None
    late: bool = False
    missing: bool = False
    attempt: int | None = None

    @classmethod
    def from_api(cls, d: dict) -> SubmissionStatus:
        return cls(assignment_id=d["assignment_id"], state=d.get("workflow_state", "unsubmitted"),
                   submitted_at=d.get("submitted_at"), late=bool(d.get("late")),
                   missing=bool(d.get("missing")), attempt=d.get("attempt"))


class Announcement(BaseModel):
    id: int
    course_id: int | None = None
    title: str
    posted_at: datetime | None = None
    message: str = ""
    html_url: str | None = None

    @classmethod
    def from_api(cls, d: dict) -> Announcement:
        ctx = d.get("context_code") or ""
        cid = int(ctx.split("_")[1]) if ctx.startswith("course_") else None
        return cls(id=d["id"], course_id=cid, title=d.get("title", ""), posted_at=d.get("posted_at"),
                   message=strip_html(d.get("message"), 800), html_url=d.get("html_url"))


class ContentHit(BaseModel):
    kind: str  # page | module_item | file | syllabus
    title: str
    url: str | None = None
    snippet: str = ""
