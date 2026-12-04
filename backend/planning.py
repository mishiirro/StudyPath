from collections import defaultdict
from collections.abc import Iterable

from ortools.sat.python import cp_model

from .recommendations import mastered
from .schemas import Goal, ScoreMap, Topic


class CalculationError(Exception):
    pass


class StudyGraph:
    def __init__(self, topics: list[Topic], scores: ScoreMap):
        self.topics = {topic.id: topic for topic in sorted(topics, key=lambda topic: topic.id)}
        self.scores = scores
        incomplete_ids = {topic_id for topic_id, score in scores.items() if not mastered(score)}
        self.incomplete = {
            topic_id: set(topic.prerequisite_ids) & incomplete_ids
            for topic_id, topic in self.topics.items()
            if topic_id in incomplete_ids
        }

    def required(self, goal: str) -> set[str]:
        pending = [goal]
        selected = set()
        while pending:
            topic_id = pending.pop()
            if topic_id in self.incomplete and topic_id not in selected:
                selected.add(topic_id)
                pending.extend(self.incomplete[topic_id])
        return selected

    def available(self, candidates: Iterable[str], completed: set[str]) -> list[str]:
        return sorted(topic_id for topic_id in candidates if self.incomplete[topic_id] <= completed)

    def order(self, selected: set[str]) -> list[str]:
        ordered = []
        completed = set()
        while len(completed) < len(selected):
            available = self.available(selected - completed, completed)
            if not available:
                raise CalculationError("Cannot order the selected lessons")
            topic_id = available[0]
            ordered.append(topic_id)
            completed.add(topic_id)
        return ordered

    def minutes(self, topic_ids: Iterable[str]) -> int:
        return sum(self.topics[topic_id].duration_minutes for topic_id in topic_ids)

    def steps(self, ordered_ids: Iterable[str]) -> list[dict]:
        return [{
            "topic_id": topic_id,
            "duration_minutes": self.topics[topic_id].duration_minutes,
            "diagnostic_required": self.scores[topic_id] is None,
        } for topic_id in ordered_ids]


def plan_goal(topics: list[Topic], scores: ScoreMap, remaining: int, goal: str) -> dict:
    graph = StudyGraph(topics, scores)
    selected = graph.required(goal)
    total = graph.minutes(selected)
    shortfall = max(0, total - remaining)
    if not selected:
        status = "already_mastered"
    elif shortfall:
        status = "insufficient_budget"
    else:
        status = "feasible"
    return {
        "goal_topic_id": goal,
        "status": status,
        "steps": graph.steps(graph.order(selected)),
        "total_minutes": total,
        "shortfall_minutes": shortfall,
    }


def require_optimum(solver: cp_model.CpSolver, status: cp_model.CpSolverStatus):
    if status != cp_model.OPTIMAL:
        raise CalculationError(f"CP-SAT did not prove an optimum: {solver.status_name(status)}")


def choose_lessons(graph: StudyGraph, goals: dict[str, int], budget: int) -> list[str]:
    model = cp_model.CpModel()
    selected = {topic_id: model.new_bool_var(topic_id) for topic_id in graph.incomplete}
    for topic_id, prerequisites in graph.incomplete.items():
        for prerequisite in sorted(prerequisites):
            model.add_implication(selected[topic_id], selected[prerequisite])

    minutes = sum(graph.topics[topic_id].duration_minutes * chosen for topic_id, chosen in selected.items())
    weight = sum(goals.get(topic_id, 0) * chosen for topic_id, chosen in selected.items())
    model.add(minutes <= budget)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    model.maximize(weight)
    require_optimum(solver, solver.solve(model))
    model.add(weight == solver.value(weight))

    model.minimize(minutes)
    require_optimum(solver, solver.solve(model))
    optimal_minutes = solver.value(minutes)
    model.add(minutes == optimal_minutes)
    model.clear_objective()

    # Extend the prefix with the smallest available ID that permits an optimal completion.
    # An available smaller ID ruled out at this prefix cannot appear in a completion of it.
    ordered = []
    completed = set()
    while optimal_minutes:
        for topic_id in graph.available(selected.keys() - completed, completed):
            chosen = selected[topic_id]
            model.add_assumption(chosen)
            status = solver.solve(model)
            model.clear_assumptions()
            if status == cp_model.INFEASIBLE:
                model.add(chosen == 0)
                continue
            require_optimum(solver, status)
            model.add(chosen == 1)
            completed.add(topic_id)
            ordered.append(topic_id)
            optimal_minutes -= graph.topics[topic_id].duration_minutes
            break
        else:
            raise CalculationError("Cannot complete the optimal sequence")
    return ordered


def optimize(topics: list[Topic], scores: ScoreMap, remaining: int, weighted_goals: list[Goal]) -> dict:
    graph = StudyGraph(topics, scores)
    weights = {goal.topic_id: goal.weight for goal in sorted(weighted_goals, key=lambda goal: goal.topic_id)}
    lessons = choose_lessons(graph, weights, remaining)
    completed = set(lessons)
    selected_goals = [goal for goal in weights if mastered(scores[goal]) or goal in completed]
    excluded = []
    prerequisite_goals = defaultdict(list)
    for goal in weights:
        required = graph.required(goal)
        if goal in selected_goals:
            for topic_id in required - {goal}:
                prerequisite_goals[topic_id].append(goal)
        else:
            minutes = graph.minutes(required)
            shortfall = max(0, minutes - remaining)
            excluded.append({
                "topic_id": goal,
                "reason": "over_budget" if shortfall else "not_in_optimal_set",
                "required_minutes": minutes,
                "shortfall_minutes": shortfall,
            })

    shared = [{
        "topic_id": topic_id,
        "goal_ids": goal_ids,
        "duration_minutes": graph.topics[topic_id].duration_minutes,
    } for topic_id, goal_ids in sorted(prerequisite_goals.items()) if len(goal_ids) >= 2]

    next_goal = None
    if excluded and all(entry["shortfall_minutes"] > 0 for entry in excluded) and not lessons:
        closest = min(excluded, key=lambda entry: (entry["shortfall_minutes"], entry["topic_id"]))
        topic_id = closest["topic_id"]
        next_goal = {
            "topic_id": topic_id,
            "additional_minutes": closest["shortfall_minutes"],
            "total_minutes": closest["required_minutes"],
            "steps": graph.steps(graph.order(graph.required(topic_id))),
        }

    if not excluded:
        status = "all_goals_reached"
    elif selected_goals:
        status = "partial"
    else:
        status = "none_achievable"
    minutes = graph.minutes(lessons)
    return {
        "status": status,
        "selected_goals": selected_goals,
        "excluded_goals": excluded,
        "steps": graph.steps(lessons),
        "total_minutes": minutes,
        "total_weight": sum(weights[goal] for goal in selected_goals),
        "remaining_minutes": remaining - minutes,
        "shared_prerequisites": shared,
        "next_reachable_goal": next_goal,
    }
