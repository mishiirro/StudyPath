from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from conftest import mutation, new_session, task_answer


@pytest.mark.parametrize(("topic", "diagnostic_answer", "lesson_answer", "minutes"), [
    ("A", "5", "6", 10),
    ("B", "True", "2", 15),
    ("C", "4", "9", 20),
    ("D", "12", "9", 10),
    ("E", "2", "2", 15),
])
def test_both_tasks_for_each_topic(client, topic, diagnostic_answer, lesson_answer, minutes):
    url, blank = new_session(client, 0, dataset="extended-a-e", profile="blank")
    diagnostic = client.get(f"{url}/diagnostics/tasks/{topic}").json()
    assert diagnostic["prompt"] and diagnostic["instructions"] is None
    assert "answer" not in diagnostic and "explanation" not in diagnostic
    assert diagnostic["cost_minutes"] == 0
    assessment = client.post(f"{url}/diagnostics/answers", json=mutation(
        blank, task_id=diagnostic["task_id"], answer=f" {diagnostic_answer} "
    ))
    assert assessment.status_code == 200
    result = assessment.json()
    assert result["correct"] and result["previous_score"] is None and result["score"] == 100
    assert result["explanation"] and result["session"]["budget"] == blank["budget"]

    prepared = client.patch(f"{url}/inputs", json=mutation(
        result["session"], budget_minutes=minutes, score_updates={**dict.fromkeys("ABCDE", 70), topic: 0},
    ))
    assert prepared.status_code == 200
    lesson = client.get(f"{url}/lesson/tasks/{topic}").json()
    assert lesson["prompt"] and lesson["instructions"] and lesson["task_id"] != diagnostic["task_id"]
    assert "answer" not in lesson and "explanation" not in lesson
    assert lesson["cost_minutes"] == minutes
    checked = client.post(f"{url}/lesson/answers", json=mutation(
        prepared.json(), task_id=lesson["task_id"], answer=lesson_answer,
    ))
    assert checked.status_code == 200
    result = checked.json()
    assert result["correct"] and result["previous_score"] == 0 and result["score"] == 100
    assert result["explanation"] and result["minutes_charged"] == minutes
    assert result["session"]["budget"] == {
        "total_minutes": minutes, "spent_minutes": minutes, "remaining_minutes": 0,
    }


def test_diagnostics_zero_and_unknown_have_different_availability(client):
    url, view = new_session(client, 15, profile="blank")
    recommendation = view["recommendation"]
    assert recommendation["status"] == "diagnostic_needed"
    assert recommendation["diagnostic_topic_ids"] == list("ABCD")
    assert recommendation["eligible_topic_ids"] == []
    task = client.get(f"{url}/diagnostics/tasks/B").json()
    assert set(task) == {
        "session_id", "revision", "task_id", "topic_id", "kind", "instructions",
        "prompt", "answer_kind", "cost_minutes",
    }
    assert task["kind"] == "diagnostic"
    assert task["instructions"] is None and task["cost_minutes"] == 0
    assert client.get(url).json() == view
    response = client.post(f"{url}/diagnostics/answers", json=mutation(
        view, task_id=task["task_id"], answer="true"
    ))
    assert response.status_code == 200
    result = response.json()
    assert result["previous_score"] is None and result["score"] == 0
    assert result["correct"] is False and result["minutes_charged"] == 0
    assert result["explanation"]
    assert result["session"]["budget"] == view["budget"]
    assert client.get(f"{url}/diagnostics/tasks/B").json()["error"]["code"] == "task_unavailable"
    assert client.get(f"{url}/lesson/tasks/B").status_code == 409
    body = task_answer(client, url, result["session"], " 5 ", topic="A", kind="diagnostics")
    updated = client.post(f"{url}/diagnostics/answers", json=body).json()["session"]
    assert updated["scores"] == {"A": 100, "B": 0, "C": None, "D": None}
    assert updated["recommendation"]["eligible_topic_ids"] == ["B"]
    assert client.get(f"{url}/history?after_seq=1").json()["events"][0]["type"] == "diagnostic_answered"


@pytest.mark.parametrize(
    ("budget", "answer", "score", "remaining", "next_topic", "b_blockers", "c_blockers"),
    [
        (35, " 2 ", 100, 20, "C", ["mastered"], []),
        (25, "1", 0, 10, "D", ["over_budget"], ["missing_prerequisites", "over_budget"]),
    ],
)
def test_lesson_success_failure_and_receipt(
    client, budget, answer, score, remaining, next_topic, b_blockers, c_blockers
):
    url, view = new_session(client, budget)
    assert view["recommendation"]["topic_id"] == "B"
    assert client.get(f"{url}/lesson/tasks/C").status_code == 409
    body = task_answer(client, url, view, answer)
    response = client.post(f"{url}/lesson/answers", json=body)
    assert response.status_code == 200
    result = response.json()
    assert result["kind"] == "lesson_check"
    assert result["correct"] == (score == 100)
    assert (result["previous_score"], result["score"], result["minutes_charged"], result["event_seq"]) == (
        40, score, 15, 2,
    )
    updated = result["session"]
    assert updated["budget"]["remaining_minutes"] == remaining
    recommendation = updated["recommendation"]
    assert recommendation["topic_id"] == next_topic
    statuses = {topic["topic_id"]: topic for topic in recommendation["topic_statuses"]}
    assert statuses["B"]["blockers"] == b_blockers
    assert statuses["C"]["blockers"] == c_blockers

    edit = client.patch(f"{url}/inputs", json=mutation(updated, budget_minutes=budget + 1))
    assert edit.status_code == 200
    replay = client.post(f"{url}/lesson/answers", json=body)
    assert replay.status_code == 200 and replay.json() == result
    conflicting_body = {**body, "answer": body["answer"] + " "}
    conflict = client.post(f"{url}/lesson/answers", json=conflicting_body)
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "request_id_conflict"
    assert conflict.json()["error"]["current_revision"] == 3
    other_operation = client.post(f"{url}/diagnostics/answers", json=body)
    assert other_operation.status_code == 409
    assert other_operation.json()["error"]["code"] == "request_id_conflict"
    events = client.get(f"{url}/history").json()["events"]
    assert [event["type"] for event in events] == ["session_started", "lesson_answered", "inputs_updated"]
    assert events[1]["minutes_charged"] == 15 and events[1]["budget"] == updated["budget"]
    assert client.get(url).json()["budget"]["spent_minutes"] == 15


def test_duplicate_answer_in_parallel_charges_once(client):
    url, view = new_session(client, 35)
    body = task_answer(client, url, view, "2")
    barrier = Barrier(2)

    def submit(_):
        barrier.wait(timeout=5)
        return client.post(f"{url}/lesson/answers", json=body)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.map(submit, range(2))
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert client.get(url).json()["budget"]["spent_minutes"] == 15
    assert len(client.get(f"{url}/history").json()["events"]) == 2


def test_nonrecommended_eligible_lesson_and_budget_floor(client):
    url, view = new_session(client, 35)
    body = task_answer(client, url, view, "9", topic="D")
    outcome = client.post(f"{url}/lesson/answers", json=body).json()
    assert outcome["correct"] and outcome["topic_id"] == "D"
    updated = outcome["session"]
    invalid = client.patch(f"{url}/inputs", json=mutation(
        updated, budget_minutes=9, score_updates={"B": 100}
    ))
    assert invalid.status_code == 422
    assert invalid.json()["error"]["fields"][0]["code"] == "below_spent"
    assert client.get(url).json() == updated
    exact = client.patch(f"{url}/inputs", json=mutation(updated, budget_minutes=10)).json()
    assert exact["budget"]["remaining_minutes"] == 0
    assert exact["recommendation"]["status"] == "insufficient_budget"


def test_stale_task_unavailable_and_invalid_answer_contract(client):
    url, view = new_session(client)
    body = task_answer(client, url, view, "2")
    invalid = client.post(f"{url}/lesson/answers", json={**body, "answer": " "})
    assert invalid.status_code == 422 and invalid.json()["error"]["fields"][0]["path"] == "/answer"
    unknown = client.post(f"{url}/lesson/answers", json={**body, "task_id": "unlisted"})
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "task_not_found"
    assert client.get(f"{url}/lesson/tasks/X").status_code == 404
    updated = client.patch(f"{url}/inputs", json=mutation(view, budget_minutes=10)).json()
    stale = client.post(f"{url}/lesson/answers", json=body)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "revision_conflict"
    locked = client.post(f"{url}/lesson/answers", json={**body, "expected_revision": updated["revision"]})
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "task_unavailable"
    assert client.get(url).json() == updated


@pytest.mark.parametrize(
    ("patch", "path", "code"),
    [
        ({"topic_edits": [{"topic_id": "A", "prerequisite_ids": ["C"]}]}, "/topic_edits/0/prerequisite_ids", "cycle"),
        ({"topic_edits": [{"topic_id": "B", "prerequisite_ids": ["B"]}]}, "/topic_edits/0/prerequisite_ids/0", "cycle"),
        ({"topic_edits": [{"topic_id": "B", "prerequisite_ids": ["A", "A"]}]}, "/topic_edits/0/prerequisite_ids", "duplicate"),
        ({"topic_edits": [{"topic_id": "B", "prerequisite_ids": ["X"]}]}, "/topic_edits/0/prerequisite_ids/0", "unknown_topic"),
        ({"topic_edits": [{"topic_id": "B"}, {"topic_id": "B"}]}, "/topic_edits/1/topic_id", "duplicate"),
        ({"topic_edits": [{"topic_id": "B", "title": " "}]}, "/topic_edits/0/title", "out_of_range"),
        ({"topic_edits": [{"topic_id": "B", "duration_minutes": 0}]}, "/topic_edits/0/duration_minutes", "out_of_range"),
        ({"score_updates": {"A": 101}}, "/score_updates/A", "out_of_range"),
        ({"score_updates": {"X": None}}, "/score_updates/X", "unknown_topic"),
        ({"goal_topic_id": "X"}, "/goal_topic_id", "unknown_topic"),
        ({"weighted_goals": [{"topic_id": "A", "weight": 0}]}, "/weighted_goals/0/weight", "out_of_range"),
        (
            {"weighted_goals": [{"topic_id": "B", "weight": 1}, {"topic_id": "B", "weight": 2}]},
            "/weighted_goals/1/topic_id", "duplicate",
        ),
        ({"budget_minutes": None}, "/budget_minutes", "invalid_type"),
    ],
)
def test_invalid_patch_has_no_side_effects(client, patch, path, code):
    url, view = new_session(client)
    body = mutation(view, budget_minutes=100)
    body.update(patch)
    response = client.patch(f"{url}/inputs", json=body)
    assert response.status_code == 422
    assert (path, code) in [(item["path"], item["code"]) for item in response.json()["error"]["fields"]]
    assert client.get(url).json() == view
    assert len(client.get(f"{url}/history").json()["events"]) == 1
    corrected = client.patch(f"{url}/inputs", json={
        "request_id": body["request_id"], "expected_revision": 1, "budget_minutes": 36
    })
    assert corrected.status_code == 200


def test_sorting_mastery_threshold_and_topic_edits(client):
    url, view = new_session(client, 10)
    updated = client.patch(f"{url}/inputs", json=mutation(
        view, score_updates={"A": 70, "B": 60},
        topic_edits=[{"topic_id": "B", "duration_minutes": 10, "title": " Новые условия "}],
    )).json()
    assert updated["recommendation"]["eligible_topic_ids"] == ["B", "D"]
    assert updated["recommendation"]["topic_statuses"][0]["mastered"] is True
    assert updated["topics"][1]["title"] == "Новые условия"
    no_op = client.patch(f"{url}/inputs", json=mutation(
        updated, topic_edits=[{"topic_id": "B", "title": " Новые условия "}]
    ))
    assert no_op.status_code == 422
    assert no_op.json()["error"]["fields"][0]["code"] == "no_change"
    changed = client.patch(f"{url}/inputs", json=mutation(
        updated, topic_edits=[{"topic_id": "D", "duration_minutes": 8, "prerequisite_ids": []}]
    )).json()
    assert changed["recommendation"]["eligible_topic_ids"] == ["D", "B"]
    assert changed["topics"][3]["prerequisite_ids"] == []
    assert client.get(f"{url}/history?after_seq=1000000000000000000000").json()["events"] == []
