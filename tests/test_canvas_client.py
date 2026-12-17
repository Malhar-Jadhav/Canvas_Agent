import httpx
import pytest
import respx

from canvas_ai.canvas.client import CanvasAuthError, CanvasClient

BASE = "https://canvas.test"


@respx.mock
def test_pagination_follows_link_header():
    route = respx.get(f"{BASE}/api/v1/courses").mock(side_effect=[
        httpx.Response(200, json=[{"id": 1, "name": "A"}],
                       headers={"Link": f'<{BASE}/api/v1/courses?page=2>; rel="next"'}),
        httpx.Response(200, json=[{"id": 2, "name": "B"}]),
    ])
    client = CanvasClient(BASE, "tok")
    assert [c.id for c in client.list_courses()] == [1, 2]
    assert route.calls[1].request.url.params["page"] == "2"


@respx.mock
def test_course_role_from_enrollments():
    respx.get(f"{BASE}/api/v1/courses").mock(return_value=httpx.Response(200, json=[
        {"id": 1, "name": "ISYE 4031 T08", "enrollments": [{"type": "ta"}]},
        {"id": 2, "name": "CS 6222", "enrollments": [{"type": "StudentEnrollment"}]},
        {"id": 3, "name": "No enrollments listed"}]))
    roles = {c.id: c.role for c in CanvasClient(BASE, "tok").list_courses()}
    assert roles == {1: "ta", 2: "student", 3: "student"}


@respx.mock
def test_retries_on_429(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    route = respx.get(f"{BASE}/api/v1/courses/1/assignments").mock(side_effect=[
        httpx.Response(429), httpx.Response(200, json=[{"id": 5, "course_id": 1, "name": "HW",
                                                       "due_at": "2030-01-01T04:59:00Z"}])])
    assert CanvasClient(BASE, "tok").list_assignments(1)[0].name == "HW"
    assert route.call_count == 2


@respx.mock
def test_401_raises_auth_error():
    respx.get(f"{BASE}/api/v1/courses").mock(return_value=httpx.Response(401))
    with pytest.raises(CanvasAuthError):
        CanvasClient(BASE, "bad").list_courses()


def test_missing_token():
    with pytest.raises(CanvasAuthError):
        CanvasClient(BASE, "")


@respx.mock
def test_quiz_detection_and_no_grade_fields():
    respx.get(f"{BASE}/api/v1/courses/1/assignments").mock(return_value=httpx.Response(200, json=[
        {"id": 7, "course_id": 1, "name": "Quiz", "submission_types": ["online_quiz"],
         "submission": {"score": 9, "grade": "A", "workflow_state": "graded"}}]))
    a = CanvasClient(BASE, "tok").list_assignments(1)[0]
    assert a.kind == "quiz" and a.submitted
    assert "score" not in a.model_dump() and "grade" not in a.model_dump()
