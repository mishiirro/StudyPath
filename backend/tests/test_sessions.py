from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from conftest import API, mutation, new_session


def test_presets_and_session_contract(client):
    response = client.get(f"{API}/datasets")
    assert response.status_code == 200
    base, extended = response.json()["datasets"]
    assert base["id"] == "base-a-d"
    assert base["initial_scores"] == {"A": 80, "B": 40, "C": 50, "D": 60}
    assert extended["id"] == "extended-a-e"
    assert extended["initial_scores"] == {**base["initial_scores"], "E": 0}
    assert extended["default_goals"] == [{"topic_id": "C", "weight": 6}, {"topic_id": "E", "weight": 9}]

    url, view = new_session(client)
    assert set(view) == {
        "session_id", "dataset_id", "revision", "mastery_threshold", "created_at", "updated_at",
        "topics", "scores", "inputs", "budget", "recommendation", "goal_plan", "optimize_plan",
    }
    assert str(UUID(view["session_id"])) == view["session_id"]
    assert view["created_at"].endswith("Z") and view["created_at"] == view["updated_at"]
    assert view["revision"] == 1
    assert view["mastery_threshold"] == 70
    assert view["topics"] == base["topics"]
    assert view["scores"] == base["initial_scores"]
    assert view["budget"] == {"total_minutes": 35, "spent_minutes": 0, "remaining_minutes": 35}
    assert view["goal_plan"] is None and view["optimize_plan"] is None
    assert client.get(url).json() == view
    assert client.get(f"{url}/recommendation").json() == {
        "session_id": view["session_id"], "revision": 1, "recommendation": view["recommendation"],
    }

    _, blank = new_session(client, 0, dataset="extended-a-e", profile="blank")
    assert blank["scores"] == dict.fromkeys("ABCDE")
    assert blank["inputs"]["weighted_goals"] == extended["default_goals"]
    assert blank["recommendation"]["diagnostic_topic_ids"] == list("ABCDE")


@pytest.mark.parametrize(
    ("overrides", "path"),
    [
        ({"budget_minutes": -1}, "/budget_minutes"),
        ({"budget_minutes": 10081}, "/budget_minutes"),
        ({"budget_minutes": True}, "/budget_minutes"),
        ({"budget_minutes": "35"}, "/budget_minutes"),
        ({"budget_minutes": 35.0}, "/budget_minutes"),
        ({"dataset_id": "other"}, "/dataset_id"),
        ({"request_id": "not-a-uuid"}, "/request_id"),
        ({"profile": 1}, "/profile"),
        ({"other": 1}, "/other"),
    ],
)
def test_create_validates_input(client, overrides, path):
    response = client.post(f"{API}/sessions", json={
        "request_id": str(uuid4()), "dataset_id": "base-a-d", "profile": "preset",
        "budget_minutes": 35, **overrides,
    })
    assert response.status_code == 422
    error = response.json()["error"]
    assert set(error) == {"code", "message", "fields", "current_revision"}
    assert error["code"] == "validation_error" and error["current_revision"] is None
    assert error["fields"][0]["path"] == path


def test_malformed_json_and_missing_resources(client):
    response = client.post(f"{API}/sessions", content="{", headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_json"
    assert client.get(f"{API}/sessions/{uuid4()}").json()["error"]["code"] == "session_not_found"
    response = client.get(f"{API}/sessions/invalid")
    assert response.status_code == 422
    assert response.json()["error"]["fields"][0]["path"] == "/path/sid"


def test_create_and_reset_receipts_survive_restart(tmp_path):
    db = tmp_path / "persistent.sqlite3"
    payload = {
        "request_id": str(uuid4()), "dataset_id": "base-a-d", "profile": "preset", "budget_minutes": 10080,
    }
    with TestClient(create_app(db)) as client:
        created = client.post(f"{API}/sessions", json=payload)
        assert created.status_code == 201
        original = created.json()
        url = f"{API}/sessions/{original['session_id']}"
        edit = client.patch(f"{url}/inputs", json=mutation(original, score_updates={"D": 75}))
        assert edit.status_code == 200
        reset_body = mutation(edit.json(), profile="blank", budget_minutes=20)
        reset = client.post(f"{url}/reset", json=reset_body)
        assert reset.status_code == 201
        new_view = reset.json()
        assert new_view["session_id"] != original["session_id"] and new_view["revision"] == 1

    with TestClient(create_app(db)) as client:
        retry = client.post(f"{API}/sessions", json=payload)
        assert retry.status_code == 201 and retry.json() == original
        conflict = client.post(f"{API}/sessions", json={**payload, "budget_minutes": 0})
        assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "request_id_conflict"
        replay = client.post(f"{url}/reset", json=reset_body)
        assert replay.status_code == 201 and replay.json() == new_view
        assert client.get(url).json() == edit.json()
        original_history = client.get(f"{url}/history?limit=1").json()
        assert original_history["revision"] == 2
        assert original_history["next_after_seq"] == 1
        assert original_history["events"][0]["type"] == "session_started"
        tail = client.get(f"{url}/history?after_seq=1").json()
        assert tail["next_after_seq"] is None
        assert tail["events"][0]["changes"] == [{"field": "score", "topic_id": "D", "before": 60, "after": 75}]
        new_history = client.get(f"{API}/sessions/{new_view['session_id']}/history").json()["events"]
        assert new_history[0]["reset_from_session_id"] == original["session_id"]
        for query in ("limit=201", "limit=0", "after_seq=-1", "extra=1"):
            assert client.get(f"{url}/history?{query}").status_code == 422


def test_concurrent_edits_share_a_revision(client):
    url, view = new_session(client)
    barrier = Barrier(2)

    def edit(score):
        barrier.wait(timeout=5)
        return client.patch(f"{url}/inputs", json=mutation(view, score_updates={"D": score}))

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(edit, [41, 42]))
    assert sorted(response.status_code for response in responses) == [200, 409]
    conflict = next(response.json()["error"] for response in responses if response.status_code == 409)
    assert conflict["code"] == "revision_conflict" and conflict["current_revision"] == 2
    assert len(client.get(f"{url}/history").json()["events"]) == 2
