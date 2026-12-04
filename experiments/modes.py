from backend.planning import optimize, plan_goal
from backend.recommendations import mastered
from backend.schemas import Goal, Topic


def summarize(goals: list[Goal], scores: dict, route: list[str], minutes: int):
    achieved = [goal for goal in goals if mastered(scores[goal.topic_id])]
    return {
        "step_topic_ids": route,
        "achieved_goal_ids": sorted(goal.topic_id for goal in achieved),
        "total_weight": sum(goal.weight for goal in achieved),
        "total_minutes": minutes,
    }


def mode_a(topics: list[Topic], scores: dict, budget: int, goals: list[Goal]):
    route = []
    remaining = budget
    ordered = sorted(topics, key=lambda topic: topic.id)
    while True:
        lesson = next((
            topic for topic in ordered
            if not mastered(scores[topic.id])
            and topic.duration_minutes <= remaining
            and all(mastered(scores[prereq]) for prereq in topic.prerequisite_ids)
        ), None)
        if lesson is None:
            break
        route.append(lesson.id)
        scores[lesson.id] = 100
        remaining -= lesson.duration_minutes
    return summarize(goals, scores, route, budget - remaining)


def mode_b(topics: list[Topic], scores: dict, budget: int, goals: list[Goal]):
    route = []
    remaining = budget
    ordered = sorted(goals, key=lambda goal: goal.topic_id)
    while True:
        best_plan = None
        best_weight = 0
        for goal in ordered:
            if mastered(scores[goal.topic_id]):
                continue
            plan = plan_goal(topics, scores, remaining, goal.topic_id)
            if plan["status"] != "feasible":
                continue
            if best_plan is None or goal.weight * best_plan["total_minutes"] > best_weight * plan["total_minutes"]:
                best_plan = plan
                best_weight = goal.weight
        if best_plan is None:
            break
        for step in best_plan["steps"]:
            topic_id = step["topic_id"]
            route.append(topic_id)
            scores[topic_id] = 100
        remaining -= best_plan["total_minutes"]
    return summarize(goals, scores, route, budget - remaining)


def mode_c(topics: list[Topic], scores: dict, budget: int, goals: list[Goal]):
    plan = optimize(topics, scores, budget, goals)
    return {
        "step_topic_ids": [step["topic_id"] for step in plan["steps"]],
        "achieved_goal_ids": plan["selected_goals"],
        "total_weight": plan["total_weight"],
        "total_minutes": plan["total_minutes"],
    }


MODES = {"A": mode_a, "B": mode_b, "C": mode_c}


def prepare_mode(snapshot):
    return (
        [Topic.model_validate(topic) for topic in snapshot["topics"]],
        snapshot["scores"].copy(),
        snapshot["budget_minutes"],
        [Goal.model_validate(goal) for goal in snapshot["goals"]],
    )
