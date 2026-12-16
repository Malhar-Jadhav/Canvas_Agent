from unittest.mock import MagicMock

from canvas_ai.integrations.gcal import GoogleCalendar

ITEM = {"id": 1, "name": "HW4", "course": "ECE 564", "type": "assignment",
        "due_at": "2027-01-20T23:59:00-05:00", "url": "https://x"}


def svc_with(existing):
    svc = MagicMock()
    svc.events().list().execute.return_value = {"items": existing}
    return svc


def test_creates_when_missing():
    svc = svc_with([])
    assert GoogleCalendar(service=svc).sync([ITEM]) == {"created": 1, "updated": 0, "unchanged": 0}


def test_unchanged_when_same():
    body = GoogleCalendar._body(ITEM, "America/New_York")
    svc = svc_with([{"id": "e1", **body}])
    assert GoogleCalendar(service=svc).sync([ITEM])["unchanged"] == 1


def test_updates_when_due_date_moved():
    body = GoogleCalendar._body({**ITEM, "due_at": "2027-01-18T23:59:00-05:00"}, "America/New_York")
    svc = svc_with([{"id": "e1", **body}])
    assert GoogleCalendar(service=svc).sync([ITEM])["updated"] == 1
