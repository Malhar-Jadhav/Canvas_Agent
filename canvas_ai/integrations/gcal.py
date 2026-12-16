"""Google Calendar: OAuth web flow + deadline sync.

Each event is tagged with the Canvas assignment id in `extendedProperties.private`, so a re-sync
updates an event whose due date moved instead of creating a duplicate.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
TAG = "canvasAssignmentId"


def _client_config(client_id: str, client_secret: str, redirect_uri: str) -> dict:
    return {"web": {"client_id": client_id, "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": [redirect_uri]}}


def _flow(client_id: str, client_secret: str, redirect_uri: str):
    from google_auth_oauthlib.flow import Flow

    # No PKCE verifier: the code exchange happens on a later Streamlit rerun with a fresh Flow object.
    return Flow.from_client_config(_client_config(client_id, client_secret, redirect_uri), scopes=SCOPES,
                                   redirect_uri=redirect_uri, autogenerate_code_verifier=False)


def auth_url(client_id: str, client_secret: str, redirect_uri: str) -> str:
    url, _state = _flow(client_id, client_secret, redirect_uri).authorization_url(
        access_type="offline", prompt="consent", include_granted_scopes="true")
    return url


def exchange_code(code: str, client_id: str, client_secret: str, redirect_uri: str):
    flow = _flow(client_id, client_secret, redirect_uri)
    flow.fetch_token(code=code)
    return flow.credentials


class GoogleCalendar:
    def __init__(self, creds: Any = None, service: Any = None, calendar_id: str = "primary") -> None:
        if service is None:
            from googleapiclient.discovery import build

            service = build("calendar", "v3", credentials=creds, cache_discovery=False)
        self.svc = service
        self.calendar_id = calendar_id

    def _find(self, assignment_id: int) -> dict | None:
        res = self.svc.events().list(calendarId=self.calendar_id, privateExtendedProperty=f"{TAG}={assignment_id}",
                                     maxResults=1, singleEvents=True).execute()
        items = res.get("items") or []
        return items[0] if items else None

    @staticmethod
    def _body(item: dict, tz: str) -> dict:
        due = datetime.fromisoformat(item["due_at"])
        return {
            "summary": f"Due: {item['name']} ({item['course']})",
            "description": f"{item.get('type', 'assignment').title()} due on Canvas.\n{item.get('url') or ''}",
            "start": {"dateTime": (due - timedelta(minutes=30)).isoformat(), "timeZone": tz},
            "end": {"dateTime": due.isoformat(), "timeZone": tz},
            "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 24 * 60},
                                                             {"method": "popup", "minutes": 120}]},
            "extendedProperties": {"private": {TAG: str(item["id"])}},
        }

    def sync(self, items: list[dict], tz: str = "America/New_York") -> dict:
        created = updated = unchanged = 0
        for item in items:
            body = self._body(item, tz)
            existing = self._find(item["id"])
            if existing is None:
                self.svc.events().insert(calendarId=self.calendar_id, body=body).execute()
                created += 1
            elif existing.get("end", {}).get("dateTime", "")[:16] != body["end"]["dateTime"][:16] \
                    or existing.get("summary") != body["summary"]:
                self.svc.events().patch(calendarId=self.calendar_id, eventId=existing["id"], body=body).execute()
                updated += 1
            else:
                unchanged += 1
        return {"created": created, "updated": updated, "unchanged": unchanged}
