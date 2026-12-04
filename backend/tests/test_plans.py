import pytest

from backend import state
from backend.planning import CalculationError, optimize
from backend.schemas import Goal, Topic
from conftest import mutation, new_session, task_answer


def step_ids(plan):
    return [step["topic_id"] for step in plan["steps"]]


@pytest.mark.parametrize(("budget", "shortfall"), [(35, 0), (30, 5)])
def test_goal_route_and_spent_time(client, budget, shortfall):
    url, initial = new_session(client, budget)
    response = client.patch(f"{url}/inputs", json=mutation(initial, goal_topic_id="C"))
    assert response.status_code == 200
    view = response.json()
    route = view["goal_plan"]
    assert step_ids(route) == ["B", "C"]
    assert route["status"] == ("insufficient_budget" if shortfall else "feasible")
    assert route["total_minutes"] == 35 and route["shortfall_minutes"] == shortfall
    assert client.get(f"{url}/plans/goal").json() == {
        "session_id": view["session_id"], "revision": view["revision"], "plan": route,
    }
    body = task_answer(client, url, view, "1")
    failed = client.post(f"{url}/lesson/answers", json=body).json()["session"]
    assert failed["budget"]["remaining_minutes"] == budget - 15
    assert failed["goal_plan"]["shortfall_minutes"] == shortfall + 15
    assert step_ids(failed["goal_plan"]) == ["B", "C"]


def test_goal_stops_at_mastered_prerequisite_and_marks_diagnostics(client):
    url, view = new_session(client, 20, profile="blank")
    edited = client.patch(f"{url}/inputs", json=mutation(
        view, goal_topic_id="C", score_updates={"B": 70}
    )).json()
    assert edited["scores"] == {"A": None, "B": 70, "C": None, "D": None}
    assert edited["goal_plan"] == {
        "goal_topic_id": "C", "status": "feasible",
        "steps": [{"topic_id": "C", "duration_minutes": 20, "diagnostic_required": True}],
        "total_minutes": 20, "shortfall_minutes": 0,
    }
    mastered = client.patch(f"{url}/inputs", json=mutation(edited, goal_topic_id="B")).json()
    assert mastered["goal_plan"]["status"] == "already_mastered"
    assert mastered["goal_plan"]["steps"] == []
    cleared = client.patch(f"{url}/inputs", json=mutation(mastered, goal_topic_id=None)).json()
    assert cleared["goal_plan"] is None


@pytest.mark.parametrize(
    ("budget", "expected_steps", "weight", "selected"),
    [(35, "BC", 6, ["C"]), (40, "BDE", 9, ["E"]), (60, "BCDE", 15, ["C", "E"])],
)
def test_optimization_control_budgets(client, budget, expected_steps, weight, selected):
    url, view = new_session(client, budget, dataset="extended-a-e")
    plan = view["optimize_plan"]
    assert client.get(f"{url}/plans/optimize").json() == {
        "session_id": view["session_id"], "revision": 1, "plan": plan,
    }
    assert step_ids(plan) == list(expected_steps)
    assert plan["total_weight"] == weight and plan["total_minutes"] == budget
    assert plan["remaining_minutes"] == 0 and plan["selected_goals"] == selected
    if budget == 35:
        assert plan["excluded_goals"] == [{
            "topic_id": "E", "reason": "over_budget", "required_minutes": 40, "shortfall_minutes": 5,
        }]
    elif budget == 40:
        assert plan["excluded_goals"] == [{
            "topic_id": "C", "reason": "not_in_optimal_set", "required_minutes": 35, "shortfall_minutes": 0,
        }]
    else:
        assert plan["status"] == "all_goals_reached" and plan["excluded_goals"] == []
        assert plan["shared_prerequisites"] == [
            {"topic_id": "B", "goal_ids": ["C", "E"], "duration_minutes": 15},
        ]


def test_failed_b_and_changed_weight_at_40(client):
    url, view = new_session(client, 40, dataset="extended-a-e")
    body = task_answer(client, url, view, "1")
    failed = client.post(f"{url}/lesson/answers", json=body).json()["session"]
    plan = failed["optimize_plan"]
    assert plan["status"] == "none_achievable" and plan["selected_goals"] == []
    assert plan["total_weight"] == 0 and plan["remaining_minutes"] == 25
    assert plan["steps"] == []
    next_goal = plan["next_reachable_goal"]
    assert step_ids(next_goal) == ["B", "C"]
    assert (next_goal["topic_id"], next_goal["additional_minutes"], next_goal["total_minutes"]) == ("C", 10, 35)

    url, view = new_session(client, 40, dataset="extended-a-e")
    updated = client.patch(f"{url}/inputs", json=mutation(
        view, weighted_goals=[{"topic_id": "E", "weight": 9}, {"topic_id": "C", "weight": 12}]
    )).json()
    plan = updated["optimize_plan"]
    assert step_ids(plan) == ["B", "C"] and plan["total_weight"] == 12
    assert plan["remaining_minutes"] == 5
    assert [goal["topic_id"] for goal in updated["inputs"]["weighted_goals"]] == ["C", "E"]
    cleared = client.patch(f"{url}/inputs", json=mutation(updated, weighted_goals=[])).json()
    assert cleared["optimize_plan"] is None


def test_credits_only_requested_goals_including_prerequisite_and_mastered(client):
    url, view = new_session(client, 35, dataset="extended-a-e")
    plan = client.patch(f"{url}/inputs", json=mutation(
        view, weighted_goals=[
            {"topic_id": "C", "weight": 8}, {"topic_id": "B", "weight": 3}, {"topic_id": "A", "weight": 2}
        ],
    )).json()["optimize_plan"]
    assert step_ids(plan) == ["B", "C"] and plan["total_weight"] == 13
    assert plan["selected_goals"] == ["A", "B", "C"]
    url, view = new_session(client, 0)
    plan = client.patch(f"{url}/inputs", json=mutation(
        view, weighted_goals=[{"topic_id": "A", "weight": 2}, {"topic_id": "B", "weight": 3}],
    )).json()["optimize_plan"]
    assert plan["status"] == "partial" and plan["total_weight"] == 2
    assert plan["next_reachable_goal"]["topic_id"] == "B"


def test_optimization_breaks_ties_by_topological_step_sequence():
    topics = [
        Topic(id=topic, title=topic, duration_minutes=5, prerequisite_ids=prerequisites)
        for topic, prerequisites in [("A", ["D"]), ("B", ["C"]), ("C", []), ("D", [])]
    ]
    scores = dict.fromkeys("ABCD", 0)
    goals = [Goal(topic_id=topic, weight=4) for topic in "AB"]
    assert step_ids(optimize(topics, scores, 10, goals)) == ["C", "B"]
    topics[2].duration_minutes = 6
    assert step_ids(optimize(topics, scores, 11, goals)) == ["D", "A"]


def test_failed_calculation_rolls_back_valid_edit(client, monkeypatch):
    url, view = new_session(client, 40, dataset="extended-a-e")
    original = state.optimize

    def fail(*_args):
        raise CalculationError("solver did not prove optimality")

    body = mutation(view, goal_topic_id="C")
    monkeypatch.setattr(state, "optimize", fail)
    error = client.patch(f"{url}/inputs", json=body)
    assert error.status_code == 500 and error.json()["error"]["code"] == "calculation_error"
    monkeypatch.setattr(state, "optimize", original)
    assert client.get(url).json() == view
    assert len(client.get(f"{url}/history").json()["events"]) == 1
    assert client.patch(f"{url}/inputs", json=body).status_code == 200
