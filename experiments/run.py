import argparse
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter_ns
from typing import Annotated, Literal

from pydantic import Field, model_validator

from backend.catalog import EXPERIMENT_INPUT_PATH, REPORT_PATH, graph_cycle, read_experiment_inputs
from backend.reports import SCENARIOS, ExperimentReport
from backend.schemas import BudgetMinutes, Goal, ScoreMap, StrictModel, Topic
from backend.state import utc_now
from experiments.controls import run_controls
from experiments.modes import MODES, mode_c, prepare_mode
from experiments.oracle import solve_oracle, valid_plan

class ExperimentProfile(StrictModel):
    id: str
    title: str
    budget_minutes: BudgetMinutes
    topics: Annotated[list[Topic], Field(min_length=6, max_length=10)]
    scores: ScoreMap
    goals: Annotated[list[Goal], Field(min_length=2)]

    @model_validator(mode="after")
    def check_graph(self):
        topic_ids = {topic.id for topic in self.topics}
        goal_ids = {goal.topic_id for goal in self.goals}
        if (
            len(topic_ids) != len(self.topics)
            or topic_ids != self.scores.keys()
            or not goal_ids <= topic_ids
            or len(goal_ids) != len(self.goals)
            or any(
                not set(topic.prerequisite_ids) <= topic_ids
                or len(set(topic.prerequisite_ids)) != len(topic.prerequisite_ids)
                for topic in self.topics
            )
            or graph_cycle(self.topics)
        ):
            raise ValueError(f"Invalid profile graph, scores or goals: {self.id}")
        return self


class ExperimentInputs(StrictModel):
    schema_version: Literal[1]
    mastery_threshold: Literal[70]
    budget_reduction_minutes: Literal[5]
    scenario_ids: list[Literal["original", "budget_minus_5", "first_c_lesson_failed"]]
    profiles: Annotated[list[ExperimentProfile], Field(min_length=4, max_length=4)]


def snapshots(data: ExperimentInputs):
    for profile in data.profiles:
        original = profile.model_dump(exclude={"id", "title"})
        original.update(profile_id=profile.id, profile_title=profile.title)
        plan = mode_c(*prepare_mode(original))
        if not plan["step_topic_ids"]:
            raise ValueError(f"Expected a first lesson in the original C plan: {profile.id}")
        failed_topic = plan["step_topic_ids"][0]
        failure_cost = next(topic.duration_minutes for topic in profile.topics if topic.id == failed_topic)
        for scenario in SCENARIOS:
            snapshot = deepcopy(original)
            snapshot.update(scenario=scenario, failed_topic_id=None, failure_cost_minutes=0)
            if scenario == "budget_minus_5":
                snapshot["budget_minutes"] -= data.budget_reduction_minutes
                if snapshot["budget_minutes"] < 0:
                    raise ValueError(f"Budget is smaller than the scenario reduction: {profile.id}")
            elif scenario == "first_c_lesson_failed":
                snapshot["failed_topic_id"] = failed_topic
                snapshot["failure_cost_minutes"] = failure_cost
                snapshot["scores"][failed_topic] = 0
                snapshot["budget_minutes"] -= failure_cost
            yield snapshot


def run_modes(snapshot, expected):
    for mode, compute in MODES.items():
        args = prepare_mode(snapshot)
        start = perf_counter_ns()
        actual = compute(*args)
        runtime_ms = (perf_counter_ns() - start) / 1_000_000
        valid = valid_plan(snapshot, actual)
        weight_gap = expected["total_weight"] - actual["total_weight"]
        minutes_gap = None
        if valid and weight_gap == 0:
            minutes_gap = actual["total_minutes"] - expected["total_minutes"]
        yield {
            "profile_id": snapshot["profile_id"],
            "scenario": snapshot["scenario"],
            "mode": mode,
            "budget_minutes": snapshot["budget_minutes"],
            "failed_topic_id": snapshot["failed_topic_id"],
            "failure_cost_minutes": snapshot["failure_cost_minutes"],
            "expected": expected,
            "actual": actual,
            "metrics": {
                "valid": valid,
                "weight_gap": weight_gap,
                "minutes_gap_at_equal_weight": minutes_gap,
                "matches_oracle": valid and weight_gap == 0 and minutes_gap == 0,
                "runtime_ms": runtime_ms,
            },
        }


def route_text(plan):
    return " → ".join(plan["step_topic_ids"]) or "без занятий"


def explain_findings(runs):
    findings = []
    greedy = next((run for run in runs if run["mode"] == "B" and run["metrics"]["weight_gap"] > 0), None)
    if greedy is not None:
        actual, expected = greedy["actual"], greedy["expected"]
        findings.append({
            "profile_id": greedy["profile_id"],
            "scenario": greedy["scenario"],
            "explanation": (
                f"Режим B выбирает очередную цель по весу за минуту. Последовательность "
                f"{route_text(actual)} даёт вес {actual['total_weight']} за {actual['total_minutes']} минут. "
                f"Совместный выбор {route_text(expected)} даёт вес {expected['total_weight']} "
                f"за {expected['total_minutes']} минут."
            ),
        })
    waste = next((
        run for run in runs if run["mode"] == "A" and (run["metrics"]["minutes_gap_at_equal_weight"] or 0) > 0
    ), None)
    if waste is not None:
        actual, expected = waste["actual"], waste["expected"]
        findings.append({
            "profile_id": waste["profile_id"],
            "scenario": waste["scenario"],
            "explanation": (
                f"Режим A продолжает брать доступные занятия по ID. План {route_text(actual)} занимает "
                f"{actual['total_minutes']} минут. План {route_text(expected)} достигает того же веса "
                f"{actual['total_weight']} за {expected['total_minutes']} минут."
            ),
        })
    if not findings:
        mismatch = next((run for run in runs if not run["metrics"]["matches_oracle"]), None)
        if mismatch is None:
            raise ValueError("Expected the profiles to demonstrate at least one difference between the modes")
        actual, expected = mismatch["actual"], mismatch["expected"]
        rule = "выбирает занятие по ID" if mismatch["mode"] == "A" else "выбирает цель по весу за минуту"
        findings.append({
            "profile_id": mismatch["profile_id"],
            "scenario": mismatch["scenario"],
            "explanation": (
                f"Режим {mismatch['mode']} {rule}. План {route_text(actual)} даёт вес "
                f"{actual['total_weight']} за {actual['total_minutes']} минут. Эталон "
                f"{route_text(expected)} даёт вес {expected['total_weight']} за {expected['total_minutes']} минут."
            ),
        })
    return findings


def build_report(source: Path):
    raw = read_experiment_inputs(source)
    data = ExperimentInputs.model_validate_json(raw)
    profiles = [profile.id for profile in data.profiles]
    if list(SCENARIOS) != data.scenario_ids or len(set(profiles)) != len(profiles):
        raise ValueError("Expected the three protocol scenarios and four distinct profile IDs")

    input_revision = hashlib.sha256(raw).hexdigest()
    inputs = list(snapshots(data))
    oracle_rows = []
    runs = []
    for snapshot in inputs:
        expected = solve_oracle(snapshot)
        oracle_rows.append({
            "profile_id": snapshot["profile_id"], "scenario": snapshot["scenario"], "expected": expected,
        })
        runs.extend(run_modes(snapshot, expected))
    summaries = [{
        "mode": mode,
        "run_count": sum(run["mode"] == mode for run in runs),
        "valid_count": sum(run["mode"] == mode and run["metrics"]["valid"] for run in runs),
        "matched_oracle_count": sum(run["mode"] == mode and run["metrics"]["matches_oracle"] for run in runs),
    } for mode in MODES]
    controls = run_controls()
    if any(row["valid_count"] != 12 for row in summaries) or summaries[2]["matched_oracle_count"] != 12:
        raise RuntimeError(f"Invalid plan or production optimizer mismatch: {summaries}")
    failed = [control["id"] for control in controls if not control["passed"]]
    if failed:
        raise RuntimeError(f"Failed API controls: {failed}")
    report = {
        "generated_at": utc_now(), "input_revision": input_revision,
        "profiles": profiles, "runs": runs, "summaries": summaries,
        "controls": controls, "findings": explain_findings(runs),
    }
    ExperimentReport.model_validate(report)
    return {
        "inputs.json": {"input_revision": input_revision, "snapshots": inputs},
        "oracle.json": {"input_revision": input_revision, "runs": oracle_rows},
        "runs.json": {"input_revision": input_revision, "runs": runs, "summaries": summaries},
        "report.json": report,
    }


def write_json(path, value):
    with NamedTemporaryFile(dir=path.parent, prefix=f"{path.stem}-", suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with temporary.open("wb") as handle:
            handle.write((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="Run and verify all StudyPath experiment scenarios")
    parser.add_argument("--output-dir", type=Path, default=REPORT_PATH.parent)
    args = parser.parse_args()
    artifacts = build_report(EXPERIMENT_INPUT_PATH)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, value in artifacts.items():
        write_json(args.output_dir / name, value)
    report = artifacts["report.json"]
    for summary in report["summaries"]:
        print(
            f"{summary['mode']}: {summary['valid_count']}/{summary['run_count']} valid, "
            f"{summary['matched_oracle_count']}/{summary['run_count']} match the oracle"
        )
    print(f"Passed {len(report['controls'])} API controls")
    print(f"Saved {args.output_dir / 'report.json'}")


if __name__ == "__main__":
    main()
