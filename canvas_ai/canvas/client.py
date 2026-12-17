"""Read-only Canvas LMS REST client: pagination via the Link header, retries on 429/5xx."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from .models import Announcement, Assignment, ContentHit, Course, SubmissionStatus, strip_html

log = logging.getLogger(__name__)


class CanvasError(RuntimeError):
    pass


class CanvasAuthError(CanvasError):
    pass


def _next_link(resp: httpx.Response) -> str | None:
    for part in resp.headers.get("link", "").split(","):
        if 'rel="next"' in part:
            return part[part.find("<") + 1: part.find(">")]
    return None


class CanvasClient:
    def __init__(self, base_url: str, token: str, *, timeout: float = 20.0,
                 max_retries: int = 3, transport: httpx.BaseTransport | None = None) -> None:
        if not token:
            raise CanvasAuthError("No Canvas API token provided.")
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self._http = httpx.Client(base_url=self.base_url, timeout=timeout, transport=transport,
                                  headers={"Authorization": f"Bearer {token}"})

    # ── low level ────────────────────────────────────────────────────
    def _request(self, url: str, params: Any = None) -> httpx.Response:
        for attempt in range(self.max_retries + 1):
            resp = self._http.get(url, params=params)
            if resp.status_code == 401:
                raise CanvasAuthError("Canvas rejected the token (401). Check that it is valid and not expired.")
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                wait = float(resp.headers.get("retry-after", 0) or 0) or 0.5 * 2 ** attempt
                log.warning("Canvas %s on %s, retrying in %.1fs", resp.status_code, url, wait)
                time.sleep(wait)
                continue
            if resp.status_code >= 400:
                raise CanvasError(f"Canvas returned {resp.status_code} for {url}")
            return resp
        raise CanvasError(f"Canvas kept failing for {url}")  # pragma: no cover

    def get_all(self, path: str, params: Any = None, max_pages: int = 20) -> list[dict]:
        out: list[dict] = []
        url: str | None = path
        for _ in range(max_pages):
            resp = self._request(url, params)
            data = resp.json()
            out.extend(data if isinstance(data, list) else [data])
            url, params = _next_link(resp), None  # next link already carries the query string
            if not url:
                break
        return out

    def get_one(self, path: str, params: Any = None) -> dict:
        return self._request(path, params).json()

    # ── endpoints ────────────────────────────────────────────────────
    def list_courses(self, include_past: bool = False) -> list[Course]:
        """Active courses; with include_past also courses whose enrollment is completed."""
        out: dict[int, Course] = {}
        for state in ["active"] + (["completed"] if include_past else []):
            raw = self.get_all("/api/v1/courses", [("enrollment_state", state), ("per_page", 100),
                                                   ("include[]", "term")])
            for c in raw:
                if c.get("name") and not c.get("access_restricted_by_date") and c["id"] not in out:
                    out[c["id"]] = Course.from_api(c, past=state == "completed")
        return list(out.values())

    def list_assignments(self, course_id: int, bucket: str | None = "upcoming") -> list[Assignment]:
        """bucket="upcoming" for future work; bucket=None for every assignment (past questions)."""
        params = [("per_page", 100), ("order_by", "due_at"), ("include[]", "submission")]
        if bucket:
            params.append(("bucket", bucket))
        raw = self.get_all(f"/api/v1/courses/{course_id}/assignments", params)
        return [Assignment.from_api(a) for a in raw]

    def get_assignment(self, course_id: int, assignment_id: int) -> Assignment:
        return Assignment.from_api(self.get_one(f"/api/v1/courses/{course_id}/assignments/{assignment_id}",
                                                [("include[]", "submission")]))

    def get_submission_status(self, course_id: int, assignment_id: int) -> SubmissionStatus:
        return SubmissionStatus.from_api(
            self.get_one(f"/api/v1/courses/{course_id}/assignments/{assignment_id}/submissions/self"))

    def list_announcements(self, course_ids: list[int], start_date: str) -> list[Announcement]:
        params = [("context_codes[]", f"course_{c}") for c in course_ids] + [("start_date", start_date),
                                                                             ("per_page", 50)]
        return [Announcement.from_api(a) for a in self.get_all("/api/v1/announcements", params)]

    def search_content(self, course_id: int, query: str) -> list[ContentHit]:
        """Search pages, module items and files by title; also scan the syllabus text."""
        hits: list[ContentHit] = []
        q = query.lower()
        searches = [
            ("page", f"/api/v1/courses/{course_id}/pages", [("search_term", query), ("per_page", 20)]),
            ("file", f"/api/v1/courses/{course_id}/files", [("search_term", query), ("per_page", 20)]),
            ("module", f"/api/v1/courses/{course_id}/modules",
             [("include[]", "items"), ("search_term", query), ("per_page", 50)]),
        ]
        for kind, path, params in searches:
            try:
                rows = self.get_all(path, params, max_pages=2)
            except CanvasError as exc:  # files/pages are often disabled for students (403/404)
                log.info("search %s skipped: %s", kind, exc)
                continue
            if kind == "module":
                for mod in rows:
                    for item in mod.get("items") or []:
                        if q in (item.get("title") or "").lower():
                            hits.append(ContentHit(kind="module_item", title=item["title"],
                                                   url=item.get("html_url"), snippet=f"Module: {mod.get('name')}"))
            else:
                for r in rows:
                    hits.append(ContentHit(kind=kind, title=r.get("title") or r.get("display_name") or "",
                                           url=r.get("html_url") or r.get("url")))
        try:
            course = self.get_one(f"/api/v1/courses/{course_id}", [("include[]", "syllabus_body")])
            syllabus = strip_html(course.get("syllabus_body"), 100_000)
            idx = syllabus.lower().find(q)
            if idx >= 0:
                hits.append(ContentHit(kind="syllabus", title="Syllabus",
                                       url=f"{self.base_url}/courses/{course_id}/assignments/syllabus",
                                       snippet=syllabus[max(0, idx - 200): idx + 400]))
        except CanvasError:
            pass
        return hits[:25]

    def close(self) -> None:
        self._http.close()
