import hashlib
import json
from copy import deepcopy
from fractions import Fraction
from functools import cache
from itertools import product
from random import Random

import pytest
from fastapi.testclient import TestClient

from backend import reports
from backend.catalog import DATA_DIR, REPORT_PATH
from backend.main import create_app
from experiments.modes import mode_c, prepare_mode
from experiments.oracle import solve_oracle, valid_plan, verify_results
from experiments.run import SCENARIOS, build_report
from conftest import API


def read_json(path):
    return json.loads(path.read_bytes())


def without_timings(document):
    clean = deepcopy(document)
    clean.pop("generated_at", None)
    for run in clean.get("runs", []):
        run.get("metrics", {}).pop("runtime_ms", None)
    return clean


def test_experiment_api_serves_report_and_pending(client, tmp_path):
    response = client.get(f"{API}/experiments")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "report": read_json(REPORT_PATH)}
    app = create_app(tmp_path / "pending.sqlite3", tmp_path / "missing-report.json")
    with TestClient(app) as pending_client:
        assert pending_client.get(f"{API}/experiments").json() == {"status": "pending", "report": None}


@pytest.mark.parametrize("damage", ["incomplete", "duplicate", "wrong summary", "stale inputs"])
def test_experiment_api_rejects_an_invalid_published_report(tmp_path, damage):
    report = read_json(REPORT_PATH)
    if damage == "incomplete":
        report = {}
    elif damage == "duplicate":
        report["runs"][0] = report["runs"][1]
    elif damage == "wrong summary":
        report["summaries"][0]["matched_oracle_count"] = 12
    else:
        report["input_revision"] = "0" * 64
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    with TestClient(create_app(tmp_path / "damaged.sqlite3", path)) as client:
        response = client.get(f"{API}/experiments")
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"


def test_published_experiment_reproduces_all_deterministic_results():
    source = DATA_DIR / "experiment-profiles.json"
    generated = build_report(source)
    revision = hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    for filename, artifact in generated.items():
        published = read_json(REPORT_PATH.parent / filename)
        assert published["input_revision"] == revision
        assert without_timings(artifact) == without_timings(published)

    report = generated["report.json"]
    expected_matrix = list(product(report["profiles"], SCENARIOS, "ABC"))
    assert [(run["profile_id"], run["scenario"], run["mode"]) for run in report["runs"]] == expected_matrix
    assert len(generated["inputs.json"]["snapshots"]) == len(generated["oracle.json"]["runs"]) == 12
    assert len({item["id"] for item in report["controls"] if item["passed"]}) == len(report["controls"]) == 15
    assert [row["valid_count"] for row in report["summaries"]] == [12, 12, 12]
    assert [row["matched_oracle_count"] for row in report["summaries"]] == [4, 10, 12]
    assert all(run["metrics"]["runtime_ms"] >= 0 for run in report["runs"])
    greedy = next(run for run in report["runs"] if (
        run["profile_id"], run["scenario"], run["mode"]
    ) == ("independent-goals", "original", "B"))
    assert greedy["actual"]["step_topic_ids"] == ["B", "D"]
    assert greedy["actual"]["total_weight"] == 18
    assert greedy["expected"]["step_topic_ids"] == ["D", "F"]
    assert greedy["expected"]["total_weight"] == 20
    assert greedy["metrics"]["minutes_gap_at_equal_weight"] is None


def test_report_revision_survives_crlf_checkout_but_detects_input_changes(client, tmp_path, monkeypatch):
    source = tmp_path / "experiment-profiles.json"
    original = (DATA_DIR / source.name).read_bytes().replace(b"\r\n", b"\n")
    source.write_bytes(original.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(reports, "EXPERIMENT_INPUT_PATH", source)
    published = read_json(REPORT_PATH)
    assert client.get(f"{API}/experiments").json() == {"status": "ready", "report": published}
    generated = build_report(source)["report.json"]
    assert without_timings(generated) == without_timings(published)

    source.write_bytes(source.read_bytes().replace(b'"budget_minutes": 60', b'"budget_minutes": 61', 1))
    response = client.get(f"{API}/experiments")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"


def test_failure_scenarios_use_the_same_snapshot_for_all_modes():
    snapshots = read_json(REPORT_PATH.parent / "inputs.json")["snapshots"]
    report = read_json(REPORT_PATH)
    for offset in range(0, len(snapshots), 3):
        original, reduced, failed = snapshots[offset:offset + 3]
        topic = failed["failed_topic_id"]
        cost = next(item["duration_minutes"] for item in original["topics"] if item["id"] == topic)
        assert reduced["budget_minutes"] == original["budget_minutes"] - 5
        assert reduced["scores"] == original["scores"]
        assert failed["scores"] == {**original["scores"], topic: 0}
        assert failed["budget_minutes"] == original["budget_minutes"] - cost
        original_c = report["runs"][offset * 3 + 2]
        assert original_c["actual"]["step_topic_ids"][0] == topic
        for row in report["runs"][(offset + 2) * 3:(offset + 3) * 3]:
            assert row["failed_topic_id"] == topic
            assert row["failure_cost_minutes"] == cost
            assert row["budget_minutes"] == failed["budget_minutes"]


def test_oracle_validates_steps_and_metrics_independently():
    snapshot = read_json(REPORT_PATH.parent / "inputs.json")["snapshots"][0]
    plan = solve_oracle(snapshot)
    assert valid_plan(snapshot, plan)
    assert not valid_plan(snapshot, {**plan, "step_topic_ids": list(reversed(plan["step_topic_ids"]))})
    assert not valid_plan(snapshot, {**plan, "total_weight": plan["total_weight"] + 1})
    assert not valid_plan({**snapshot, "budget_minutes": plan["total_minutes"] - 1}, plan)


def test_standalone_oracle_checks_all_artifacts():
    assert verify_results(REPORT_PATH.parent) == {"A": 4, "B": 10, "C": 12}


def test_cp_sat_matches_independent_oracle_on_varied_small_dags():
    rng = Random(2026)
    ids = list("ABCDEFG")
    for _ in range(32):
        topological_order = rng.sample(ids, len(ids))
        topics = [{
            "id": topic, "title": topic, "duration_minutes": rng.randint(1, 6),
            "prerequisite_ids": [pre for pre in topological_order[:index] if rng.random() < 0.3],
        } for index, topic in enumerate(topological_order)]
        snapshot = {
            "topics": topics, "scores": {topic: rng.choice([None, 0, 65, 70, 100]) for topic in ids},
            "budget_minutes": rng.randint(0, 18),
            "goals": [{"topic_id": topic, "weight": rng.randint(1, 4)} for topic in rng.sample(ids, 4)],
        }
        assert mode_c(*prepare_mode(snapshot)) == solve_oracle(snapshot)


def feasible_steps(topics, learned, remaining):
    return sorted(
        topic["id"] for topic in topics.values()
        if topic["id"] not in learned and topic["duration_minutes"] <= remaining
        and learned.issuperset(topic["prerequisite_ids"])
    )


def search_sequences(topics, weights, learned, remaining):
    # This audit search follows executable prefixes instead of enumerating subsets.
    @cache
    def visit(completed, budget):
        best = (-sum(weights.get(topic, 0) for topic in completed), 0, ())
        for topic in feasible_steps(topics, completed, budget):
            minutes = topics[topic]["duration_minutes"]
            weight, future_minutes, tail = visit(completed | {topic}, budget - minutes)
            best = min(best, (weight, minutes + future_minutes, (topic, *tail)))
        return best

    weight, minutes, route = visit(learned, remaining)
    return -weight, minutes, list(route)


def prescribed_route(mode, topics, weights, learned, remaining):
    result = []
    while True:
        if mode == "A":
            route = feasible_steps(topics, learned, remaining)[:1]
        else:
            choices = []
            for goal in weights.keys() - learned:
                _, cost, path = search_sequences(topics, {goal: 1}, learned, remaining)
                if path:
                    choices.append((-Fraction(weights[goal], cost), goal, path))
            route = min(choices)[2] if choices else []
        if not route:
            return result
        result.extend(route)
        learned = learned.union(route)
        remaining -= sum(topics[topic]["duration_minutes"] for topic in route)


def test_independent_audit_of_every_published_run():
    snapshots = read_json(REPORT_PATH.parent / "inputs.json")["snapshots"]
    separate_oracle = read_json(REPORT_PATH.parent / "oracle.json")["runs"]
    report_rows = read_json(REPORT_PATH)["runs"]
    for index, snapshot in enumerate(snapshots):
        topics = {topic["id"]: topic for topic in snapshot["topics"]}
        weights = {goal["topic_id"]: goal["weight"] for goal in snapshot["goals"]}
        learned = frozenset(topic for topic, score in snapshot["scores"].items() if score is not None and score >= 70)
        budget = snapshot["budget_minutes"]
        weight, minutes, route = search_sequences(topics, weights, learned, budget)
        expected = {
            "step_topic_ids": route, "achieved_goal_ids": sorted(weights.keys() & learned.union(route)),
            "total_weight": weight, "total_minutes": minutes,
        }
        assert separate_oracle[index]["expected"] == expected
        for row in report_rows[index * 3:(index + 1) * 3]:
            assert (row["profile_id"], row["scenario"], row["budget_minutes"]) == (
                snapshot["profile_id"], snapshot["scenario"], budget,
            )
            assert row["expected"] == expected
            actual = row["actual"]
            steps = actual["step_topic_ids"]
            mode = row["mode"]
            assert steps == (route if mode == "C" else prescribed_route(mode, topics, weights, learned, budget))

            current, remaining = learned, budget
            for topic in steps:
                assert topic in feasible_steps(topics, current, remaining)
                remaining -= topics[topic]["duration_minutes"]
                current = current | {topic}
            achieved = sorted(weights.keys() & current)
            assert actual["achieved_goal_ids"] == achieved
            assert actual["total_minutes"] == budget - remaining
            assert actual["total_weight"] == sum(weights[goal] for goal in achieved)
            gap = weight - actual["total_weight"]
            minutes_gap = actual["total_minutes"] - minutes if gap == 0 else None
            assert row["metrics"]["valid"] is True
            assert row["metrics"]["weight_gap"] == gap
            assert row["metrics"]["minutes_gap_at_equal_weight"] == minutes_gap
            assert row["metrics"]["matches_oracle"] == (gap == 0 and minutes_gap == 0)
