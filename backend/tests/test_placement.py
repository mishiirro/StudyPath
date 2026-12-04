from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.catalog import load_datasets
from backend.main import create_app
from backend.placement import load_placement_bank
from conftest import API, mutation, task_answer

BASE = f"{API}/placement/base-a-d"


def placement_body(dataset="base-a-d", budget=35, mistakes=()):
    bank = load_placement_bank(load_datasets())[dataset]
    return {
        "request_id": str(uuid4()),
        "budget_minutes": budget,
        "answers": {
            q.question_id: (
                (q.correct_option + 1) % len(q.options) if q.question_id in mistakes else q.correct_option
            )
            for q in bank
        },
    }


@pytest.mark.parametrize(("dataset", "count"), [("base-a-d", 20), ("extended-a-e", 25)])
def test_placement_lists_questions_without_solutions(client, dataset, count):
    response = client.get(f"{API}/placement/{dataset}")
    assert response.status_code == 200
    questions = response.json()["questions"]
    assert len(questions) == count
    assert all(set(question) == {"question_id", "topic_id", "prompt", "options"} for question in questions)


def test_placement_report_drives_recommendation_and_stays_historical(tmp_path):
    db = tmp_path / "placement.sqlite3"
    mistakes = ("B-1", "B-2", "C-1", "C-2", "C-3")
    body = placement_body(mistakes=mistakes)
    with TestClient(create_app(db)) as client:
        result = client.post(BASE, json=body)
        assert result.status_code == 201, result.text
        view = result.json()
        report = view["placement"]
        assert (report["correct"], report["total"], report["score"]) == (15, 20, 75)
        assert view["scores"] == {"A": 100, "B": 60, "C": 40, "D": 100}
        assert view["budget"] == {"total_minutes": 35, "spent_minutes": 0, "remaining_minutes": 35}
        assert view["recommendation"]["topic_id"] == "B"
        assert set(item["question_id"] for item in report["mistakes"]) == set(mistakes)
        assert all(item["selected_option"] != item["correct_option"] and item["explanation"]
                   for item in report["mistakes"])
        assert [step["topic_id"] for step in report["steps"]] == ["B", "C"]
        assert [step["duration_minutes"] for step in report["steps"]] == [15, 20]
        assert all(step["instructions"] for step in report["steps"])
        assert report["total_minutes"] == 35 and report["shortfall_minutes"] == 0

        url = f"{API}/sessions/{view['session_id']}"
        answer = task_answer(client, url, view, "2")
        after = client.post(f"{url}/lesson/answers", json=answer).json()["session"]
        assert after["scores"]["B"] == 100
        assert after["recommendation"]["topic_id"] == "C"
        assert after["budget"]["remaining_minutes"] == 20
        assert after["placement"] == report
        events = client.get(f"{url}/history").json()["events"]
        assert [event["type"] for event in events] == ["session_started", "lesson_answered"]
        assert events[0]["profile"] == "placement"

    with TestClient(create_app(db)) as client:
        assert client.get(url).json() == after
        retry = client.post(BASE, json=body)
        assert retry.status_code == 201 and retry.json() == view
        collision = client.post(BASE, json={**body, "budget_minutes": 30})
        assert collision.status_code == 409
        assert client.get(url).json() == after


def test_placement_rejects_invalid_answers_and_accepts_corrected_request(client):
    valid = placement_body()
    invalid = dict(valid["answers"])
    invalid.pop("A-1")
    invalid["B-1"] = 3
    invalid["extra/question"] = 0
    response = client.post(BASE, json={**valid, "answers": invalid})
    assert response.status_code == 422
    assert {field["path"] for field in response.json()["error"]["fields"]} == {
        "/answers/A-1", "/answers/B-1", "/answers/extra~1question",
    }
    corrected = client.post(BASE, json=valid)
    assert corrected.status_code == 201
    report = corrected.json()["placement"]
    assert report["score"] == 100
    assert report["mistakes"] == report["steps"] == []
    assert report["total_minutes"] == 0


def test_placement_shortfall_uses_each_prerequisite_once(client):
    response = client.post(f"{API}/placement/extended-a-e", json=placement_body(
        "extended-a-e", budget=30, mistakes=("B-1", "B-2", "C-1", "C-2", "E-1", "E-2"),
    ))
    assert response.status_code == 201, response.text
    report = response.json()["placement"]
    assert [step["topic_id"] for step in report["steps"]] == ["B", "C", "E"]
    assert report["total_minutes"] == 50
    assert report["shortfall_minutes"] == 20
