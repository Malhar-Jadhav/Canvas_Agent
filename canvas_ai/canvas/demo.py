"""Offline sample data: lets anyone (recruiters, tests) try the app without a Canvas token."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .models import Announcement, Assignment, ContentHit, Course, SubmissionStatus


class DemoCanvasClient:
    base_url = "https://demo.instructure.com"

    def __init__(self, now: datetime | None = None) -> None:
        n = (now or datetime.now(timezone.utc)).replace(minute=59, second=0, microsecond=0)
        self.courses = [Course(id=101, name="ECE 564 - ASIC Design", course_code="ECE 564", term="Spring 2027"),
                        Course(id=102, name="CSC 591 - Applied LLMs", course_code="CSC 591", term="Spring 2027"),
                        Course(id=103, name="CS 6222 - Computer Networks", course_code="CS 6222", term="Fall 2026",
                               past=True)]

        def a(i, cid, name, days, kind="assignment", submitted=False):
            return Assignment(id=i, course_id=cid, name=name, due_at=n + timedelta(days=days), points_possible=100,
                              html_url=f"{self.base_url}/courses/{cid}/assignments/{i}", kind=kind,
                              submitted=submitted, description=f"Instructions for {name}.")

        self.assignments = {101: [a(1, 101, "HW4: Pipelined MAC", 2), a(2, 101, "Quiz 3", 5, "quiz"),
                                  a(3, 101, "Project Milestone 1", 12, submitted=True)],
                            102: [a(4, 102, "Lab 2: Tool calling", 3), a(5, 102, "Reading quiz 4", 9, "quiz")],
                            103: [a(6, 103, "Final project report", -10, submitted=True),
                                  a(7, 103, "Problem set 5", -20, submitted=True)]}

    def list_courses(self, include_past=False):
        return [c for c in self.courses if include_past or not c.past]

    def list_assignments(self, course_id, bucket="upcoming"):
        rows = self.assignments.get(course_id, [])
        if bucket == "upcoming":
            return [a for a in rows if a.due_at and a.due_at > datetime.now(timezone.utc)]
        return rows

    def get_assignment(self, course_id, assignment_id):
        return next(x for x in self.assignments[course_id] if x.id == assignment_id)

    def get_submission_status(self, course_id, assignment_id):
        a = self.get_assignment(course_id, assignment_id)
        return SubmissionStatus(assignment_id=a.id, state="submitted" if a.submitted else "unsubmitted",
                                submitted_at=a.due_at - timedelta(days=1) if a.submitted else None)

    def list_announcements(self, course_ids, start_date):
        return [Announcement(id=9, course_id=101, title="Office hours moved to Thursday",
                             posted_at=datetime.now(timezone.utc) - timedelta(days=1),
                             message="This week's office hours are Thursday 3-5 PM in EB2 1025.")]

    def search_content(self, course_id, query):
        if course_id == 101 and "late" in query.lower():
            return [ContentHit(kind="syllabus", title="Syllabus", snippet="Late work loses 10% per day, up to 3 days.")]
        return [ContentHit(kind="file", title=f"{query.title()} handout.pdf",
                           url=f"{self.base_url}/courses/{course_id}/files/1")]

    def close(self):
        pass
