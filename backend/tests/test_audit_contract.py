import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend import state
from backend.main import create_app
from conftest import API, mutation, new_session, task_answer

JSON_HEADERS = {"Content-Type": "application/json"}


@pytest.mark.parametrize("invalid_json", [
    b'{"budget_minutes": NaN}',
    b'{"budget_minutes": Infinity}',
    '{"budget_minutes": 35}'.encode("utf-16"),
    b'{"title": "\\ud800"}',
])
def test_requests_reject_invalid_utf8_json(client, invalid_json):
    response = client.post(f"{API}/sessions", content=invalid_json, headers=JSON_HEADERS)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_json"


def test_invalid_unicode_edit_preserves_snapshot_and_accepts_corrected_request(client):
    url, before = new_session(client)
    broken = mutation(before, topic_edits=[{"topic_id": "A", "title": chr(0xD800)}])
    response = client.patch(f"{url}/inputs", content=json.dumps(broken), headers=JSON_HEADERS)
    assert response.status_code == 400
    assert client.get(url).json() == before
    assert len(client.get(f"{url}/history").json()["events"]) == 1

    fixed = {**broken, "topic_edits": [{"topic_id": "A", "title": "  Переменные 🧮  "}]}
    response = client.patch(f"{url}/inputs", content=json.dumps(fixed), headers=JSON_HEADERS)
    assert response.status_code == 200
    assert response.json()["topics"][0]["title"] == "Переменные 🧮"


def test_conflicting_used_key_precedes_field_validation(client):
    create = {
        "request_id": str(uuid4()), "dataset_id": "base-a-d", "profile": "preset", "budget_minutes": 35,
    }
    response = client.post(f"{API}/sessions", json=create)
    assert response.status_code == 201
    before = response.json()
    incompatible_create = client.post(f"{API}/sessions", json={**create, "budget_minutes": -1})
    assert incompatible_create.status_code == 409
    assert incompatible_create.json()["error"]["code"] == "request_id_conflict"

    url = f"{API}/sessions/{before['session_id']}"
    body = task_answer(client, url, before, "2")
    accepted = client.post(f"{url}/lesson/answers", json=body)
    assert accepted.status_code == 200
    for path, payload in (
        ("lesson/answers", {**body, "answer": ""}),
        ("reset", mutation(before, request_id=body["request_id"], budget_minutes=20)),
    ):
        response = client.post(f"{url}/{path}", json=payload)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "request_id_conflict"
        assert response.json()["error"]["current_revision"] == 2
    replay = client.post(f"{url}/lesson/answers", json=body)
    assert replay.status_code == 200 and replay.content == accepted.content
    assert len(client.get(f"{url}/history").json()["events"]) == 2


def test_query_fields_follow_the_contract(client):
    url, _ = new_session(client)
    for path, code, location in [
        (f"{url}?a%2Fb~c=1", "unknown_field", "/query/a~1b~0c"),
        (f"{url}/history?unexpected=1", "unknown_field", "/query/unexpected"),
        (f"{url}/history?limit=1&limit=2", "duplicate", "/query/limit"),
    ]:
        response = client.get(path)
        assert response.status_code == 422
        fields = response.json()["error"]["fields"]
        assert [(field["path"], field["code"]) for field in fields] == [(location, code)]


def test_response_schema_validation_rollback(tmp_path, monkeypatch):
    original_view = state.SessionState.view

    def incomplete_view(self):
        result = original_view(self)
        result.pop("budget")
        return result

    with TestClient(create_app(tmp_path / "audit.sqlite3"), raise_server_exceptions=False) as client:
        url, before = new_session(client)
        body = mutation(before, budget_minutes=36)
        with monkeypatch.context() as patch:
            patch.setattr(state.SessionState, "view", incomplete_view)
            failure = client.patch(f"{url}/inputs", json=body)
        assert failure.status_code == 500
        assert failure.json()["error"]["code"] == "internal_error"
        assert client.get(url).json() == before
        assert len(client.get(f"{url}/history").json()["events"]) == 1
        assert client.patch(f"{url}/inputs", json=body).status_code == 200


def test_openapi_documents_the_contract(client):
    schema = client.get("/openapi.json").json()
    schemas = schema["components"]["schemas"]
    expected = {
        "/datasets": {"get": (200, "DatasetList")},
        "/placement/{dataset_id}": {"get": (200, "PlacementTest"), "post": (201, "SessionView")},
        "/sessions": {"post": (201, "SessionView")},
        "/sessions/{sid}": {"get": (200, "SessionView")},
        "/sessions/{sid}/reset": {"post": (201, "SessionView")},
        "/sessions/{sid}/inputs": {"patch": (200, "SessionView")},
        "/sessions/{sid}/diagnostics/tasks/{topic_id}": {"get": (200, "TaskView")},
        "/sessions/{sid}/diagnostics/answers": {"post": (200, "AnswerResult")},
        "/sessions/{sid}/lesson/tasks/{topic_id}": {"get": (200, "TaskView")},
        "/sessions/{sid}/lesson/answers": {"post": (200, "AnswerResult")},
        "/sessions/{sid}/recommendation": {"get": (200, "RecommendationView")},
        "/sessions/{sid}/plans/goal": {"get": (200, "GoalView")},
        "/sessions/{sid}/plans/optimize": {"get": (200, "OptimizeView")},
        "/sessions/{sid}/history": {"get": (200, "HistoryPage")},
        "/experiments": {"get": (200, None)},
    }
    assert schema["paths"].keys() == {API + path for path in expected}
    for path, methods in expected.items():
        for method, (status, name) in methods.items():
            responses = schema["paths"][API + path][method]["responses"]
            success = responses[str(status)]["content"]["application/json"]["schema"]
            if name is None:
                assert success["anyOf"] == [
                    {"$ref": "#/components/schemas/ExperimentReady"}, {"$ref": "#/components/schemas/ExperimentPending"}
                ]
            else:
                assert success["$ref"] == f"#/components/schemas/{name}"
            for code, details in responses.items():
                if int(code) >= 400:
                    assert details["content"]["application/json"]["schema"]["$ref"] == (
                        "#/components/schemas/ErrorResponse"
                    )
    assert set(schemas["ErrorResponse"]["required"]) == {"error"}
    assert set(schemas["EditInputs"]["required"]) == {"request_id", "expected_revision"}
    budget = schemas["EditInputs"]["properties"]["budget_minutes"]
    assert budget["type"] == "integer" and "default" not in budget
    goal = schemas["EditInputs"]["properties"]["goal_topic_id"]
    assert {"type": "null"} in goal["anyOf"]
