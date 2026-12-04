"""Exhaustive reference and independent verification using only the snapshots."""

import argparse
import json
from itertools import combinations
from pathlib import Path


def _plan(snapshot, route, minutes, learned):
    achieved = sorted(goal["topic_id"] for goal in snapshot["goals"] if goal["topic_id"] in learned)
    return {
        "step_topic_ids": list(route),
        "achieved_goal_ids": achieved,
        "total_weight": sum(goal["weight"] for goal in snapshot["goals"] if goal["topic_id"] in learned),
        "total_minutes": minutes,
    }


def _initially_learned(snapshot):
    return {topic for topic, score in snapshot["scores"].items() if score is not None and score >= 70}


def solve_oracle(snapshot):
    topics = {topic["id"]: topic for topic in snapshot["topics"]}
    learned = _initially_learned(snapshot)
    unlearned = sorted(topics.keys() - learned)
    best_key = None
    best = None

    for size in range(len(unlearned) + 1):
        for subset in combinations(unlearned, size):
            minutes = sum(topics[topic]["duration_minutes"] for topic in subset)
            if minutes > snapshot["budget_minutes"]:
                continue
            gained = learned.union(subset)
            if any(
                dependency not in gained
                for topic in subset
                for dependency in topics[topic]["prerequisite_ids"]
            ):
                continue

            remaining = set(subset)
            current = learned.copy()
            route = []
            while remaining:
                next_topic = min(
                    topic for topic in remaining if all(
                        dependency in current for dependency in topics[topic]["prerequisite_ids"]
                    )
                )
                remaining.remove(next_topic)
                current.add(next_topic)
                route.append(next_topic)

            plan = _plan(snapshot, route, minutes, gained)
            key = (-plan["total_weight"], minutes, route)
            if best_key is None or key < best_key:
                best_key, best = key, plan
    return best


def valid_plan(snapshot, plan):
    topics = {topic["id"]: topic for topic in snapshot["topics"]}
    learned = _initially_learned(snapshot)
    minutes = 0
    for topic_id in plan["step_topic_ids"]:
        topic = topics.get(topic_id)
        if topic is None or topic_id in learned or not set(topic["prerequisite_ids"]) <= learned:
            return False
        minutes += topic["duration_minutes"]
        if minutes > snapshot["budget_minutes"]:
            return False
        learned.add(topic_id)
    return plan == _plan(snapshot, plan["step_topic_ids"], minutes, learned)


def verify_results(directory: Path):
    inputs, reference, results = (
        json.loads((directory / name).read_bytes())
        for name in ("inputs.json", "oracle.json", "runs.json")
    )
    if len({document["input_revision"] for document in (inputs, reference, results)}) != 1:
        raise ValueError("Input revisions differ across artifacts")

    def key(row):
        return row["profile_id"], row["scenario"]

    snapshots = {key(row): row for row in inputs["snapshots"]}
    expected = {key(row): row["expected"] for row in reference["runs"]}
    runs = results["runs"]
    if (
        len(inputs["snapshots"]) != 12 or len(snapshots) != 12
        or len(reference["runs"]) != 12 or expected.keys() != snapshots.keys()
        or len(runs) != 36
        or {(key(row), row["mode"]) for row in runs} != {(item, mode) for item in snapshots for mode in "ABC"}
    ):
        raise ValueError("Expected 12 snapshots, 12 reference plans and 36 distinct runs")

    recomputed = {item: solve_oracle(snapshot) for item, snapshot in snapshots.items()}
    if expected != recomputed:
        raise ValueError("Published reference plans differ from the independent search")

    matches = dict.fromkeys("ABC", 0)
    for run in runs:
        item = key(run)
        snapshot, oracle = snapshots[item], recomputed[item]
        actual, metrics = run["actual"], run["metrics"]
        weight_gap = oracle["total_weight"] - actual["total_weight"]
        minutes_gap = actual["total_minutes"] - oracle["total_minutes"] if weight_gap == 0 else None
        match = weight_gap == 0 and minutes_gap == 0
        if (
            any(run[field] != snapshot[field] for field in ("budget_minutes", "failed_topic_id", "failure_cost_minutes"))
            or run["expected"] != oracle or not valid_plan(snapshot, actual) or not metrics["valid"]
            or metrics["weight_gap"] != weight_gap or metrics["minutes_gap_at_equal_weight"] != minutes_gap
            or metrics["matches_oracle"] != match
        ):
            raise ValueError(f"Invalid plan or metrics for {item}, mode {run['mode']}")
        matches[run["mode"]] += match

    summaries = [
        {"mode": mode, "run_count": 12, "valid_count": 12, "matched_oracle_count": count}
        for mode, count in matches.items()
    ]
    if summaries != results["summaries"] or matches["C"] != 12:
        raise ValueError("Incorrect summary or mode C differs from the reference")
    return matches


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify StudyPath artifacts without the production solver")
    parser.add_argument("results_dir", nargs="?", type=Path, default=Path(__file__).with_name("results"))
    matches = verify_results(parser.parse_args().results_dir)
    print("12 reference plans and 36 valid runs verified")
    for mode, count in matches.items():
        print(f"{mode}: {count}/12 match the oracle")
