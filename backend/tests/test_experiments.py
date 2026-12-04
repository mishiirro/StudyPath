import hashlib
import json
from copy import deepcopy
from itertools import product
from random import Random

from fastapi.testclient import TestClient

from backend.catalog import DATA_DIR, REPORT_PATH
from backend.main import create_app
from experiments.modes import mode_c, prepare_mode
from experiments.oracle import solve_oracle, valid_plan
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


def test_published_experiment_reproduces_all_deterministic_results():
    source = DATA_DIR / "experiment-profiles.json"
    generated = build_report(source)
    revision = hashlib.sha256(source.read_bytes()).hexdigest()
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
