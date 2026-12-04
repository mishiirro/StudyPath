"""Exhaustive reference and independent verification using only the snapshot."""

from itertools import combinations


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
