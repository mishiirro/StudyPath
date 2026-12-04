from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import create_app

API = "/api/v1"
CORRECT_LESSON_ANSWERS = {"B": "2", "C": "9", "D": "9"}


class ControlAPI:
    def __init__(self, client):
        self.client = client

    def call(self, method, path, status=200, **kwargs):
        response = self.client.request(method, f"{API}/{path}", **kwargs)
        if response.status_code != status:
            raise RuntimeError(f"{method} {path}: expected {status}, got {response.status_code} {response.text}")
        return response.json()

    def start(self, budget, dataset="base-a-d"):
        return self.call("POST", "sessions", status=201, json={
            "request_id": str(uuid4()), "dataset_id": dataset, "profile": "preset", "budget_minutes": budget,
        })

    def edit(self, view, **fields):
        return self.call("PATCH", f"sessions/{view['session_id']}/inputs", json={
            "request_id": str(uuid4()), "expected_revision": view["revision"], **fields,
        })

    def answer(self, view, topic, answer):
        url = f"sessions/{view['session_id']}/lesson"
        task = self.call("GET", f"{url}/tasks/{topic}")
        return self.call("POST", f"{url}/answers", json={
            "request_id": str(uuid4()), "expected_revision": task["revision"],
            "task_id": task["task_id"], "answer": answer,
        })["session"]


def format_value(value):
    if isinstance(value, list):
        return " → ".join(value) or "пустой"
    if value is None:
        return "нет"
    return str(value)


def comparison(id_, title, input_summary, expected, actual):
    def summarize(fields):
        return ", ".join(f"{key} — {format_value(value)}" for key, value in fields.items())

    return {
        "id": id_,
        "title": title,
        "input_summary": input_summary,
        "expected_summary": summarize(expected),
        "actual_summary": summarize(actual),
        "passed": expected == actual,
        "expected_completed_lessons": expected.get("число занятий"),
        "actual_completed_lessons": actual.get("число занятий"),
    }


def fixed_and_adaptive(api):
    for modified in (False, True):
        for mode in ("fixed", "adaptive"):
            view = api.start(35)
            if modified:
                view = api.edit(view, score_updates={"D": 20}, topic_edits=[
                    {"topic_id": "D", "duration_minutes": 25},
                ])
            route = []
            if mode == "fixed":
                for topic_id in "ABCD":
                    if topic_id in view["recommendation"]["eligible_topic_ids"]:
                        view = api.answer(view, topic_id, CORRECT_LESSON_ANSWERS[topic_id])
                        route.append(topic_id)
            else:
                while topic_id := view["recommendation"]["topic_id"]:
                    view = api.answer(view, topic_id, CORRECT_LESSON_ANSWERS[topic_id])
                    route.append(topic_id)
            expected = {"маршрут": ["B", "C"], "минуты": 35, "число занятий": 2}
            if modified and mode == "adaptive":
                expected = {"маршрут": ["D"], "минуты": 25, "число занятий": 1}
            label = "changed" if modified else "base"
            yield comparison(
                f"recommendation-{label}-{mode}",
                "Фиксированный порядок" if mode == "fixed" else "Адаптивная рекомендация",
                "A–D, 35 мин, D = 20%, длительность D = 25 мин" if modified else "A–D, 35 мин",
                expected,
                {"маршрут": route, "минуты": view["budget"]["spent_minutes"], "число занятий": len(route)},
            )


def recommendation_fields(view):
    recommendation = view["recommendation"]
    by_id = {status["topic_id"]: status for status in recommendation["topic_statuses"]}
    return {
        "следующее занятие": recommendation["topic_id"],
        "балл B": view["scores"]["B"],
        "остаток": view["budget"]["remaining_minutes"],
        "недостающие для C": by_id["C"]["missing_prerequisite_ids"],
        "минут не хватает для B": by_id["B"]["extra_minutes"],
    }


def recommendation_controls(api):
    cases = [
        ("initial", "Стартовая рекомендация", 35, None, "B", 40, 35, ["B"], 0),
        ("correct", "Верный ответ на B", 35, "2", "C", 100, 20, [], 0),
        ("incorrect", "Неверный ответ на B", 25, "1", "D", 0, 10, ["B"], 5),
    ]
    for case, title, budget, answer, next_id, score, remaining, missing, extra in cases:
        view = api.start(budget)
        if answer is not None:
            view = api.answer(view, "B", answer)
        yield comparison(f"lesson-{case}", title, f"A–D, {budget} мин", {
            "следующее занятие": next_id, "балл B": score, "остаток": remaining,
            "недостающие для C": missing, "минут не хватает для B": extra,
        }, recommendation_fields(view))


def goal_controls(api):
    for budget, failed, remaining, deficit in [(35, False, 35, 0), (30, False, 30, 5), (35, True, 20, 15)]:
        view = api.edit(api.start(budget), goal_topic_id="C")
        if failed:
            view = api.answer(view, "B", "1")
        plan = view["goal_plan"]
        yield comparison(
            f"goal-c-{budget}" + ("-failed" if failed else ""),
            "Маршрут к C",
            f"A–D, {budget} мин, цель C" + (", B неверно" if failed else ""),
            {"маршрут": ["B", "C"], "минуты": 35, "остаток": remaining, "дефицит": deficit},
            {
                "маршрут": [step["topic_id"] for step in plan["steps"]],
                "минуты": plan["total_minutes"], "остаток": view["budget"]["remaining_minutes"],
                "дефицит": plan["shortfall_minutes"],
            },
        )


def format_exclusion(topic, reason, minutes, shortfall):
    return f"{topic} ({reason}, нужно {minutes} мин, дефицит {shortfall})"


def optimization_fields(view):
    plan = view["optimize_plan"]
    next_goal = plan["next_reachable_goal"]
    return {
        "маршрут": [step["topic_id"] for step in plan["steps"]],
        "вес": plan["total_weight"],
        "минуты": plan["total_minutes"],
        "остаток": view["budget"]["remaining_minutes"],
        "остаток по плану": plan["remaining_minutes"],
        "исключены": ", ".join(
            format_exclusion(item["topic_id"], item["reason"], item["required_minutes"], item["shortfall_minutes"])
            for item in plan["excluded_goals"]
        ) or None,
        "общие предпосылки": ", ".join(
            f"{item['topic_id']} ({item['duration_minutes']} мин, {', '.join(item['goal_ids'])})"
            for item in plan["shared_prerequisites"]
        ) or None,
        "ближайшая цель": next_goal["topic_id"] if next_goal else None,
        "её маршрут": [step["topic_id"] for step in next_goal["steps"]] if next_goal else None,
        "её общая стоимость": next_goal["total_minutes"] if next_goal else None,
        "её дефицит": next_goal["additional_minutes"] if next_goal else None,
    }


def optimization_controls(api):
    excluded_c = format_exclusion("C", "not_in_optimal_set", 35, 0)
    excluded_e = format_exclusion("E", "not_in_optimal_set", 40, 0)
    cases = [
        ("35", 35, "BC", 6, 35, format_exclusion("E", "over_budget", 40, 5)),
        ("40", 40, "BDE", 9, 40, excluded_c),
        ("60", 60, "BCDE", 15, 60, None),
        ("40-failed", 40, "", 0, 0, ", ".join((
            format_exclusion("C", "over_budget", 35, 10), format_exclusion("E", "over_budget", 40, 15),
        ))),
        ("40-reweighted", 40, "BC", 12, 35, excluded_e),
    ]
    for case, budget, route, weight, minutes, excluded in cases:
        view = api.start(budget, "extended-a-e")
        remaining, c_weight, explanation = budget, 6, ""
        next_goal, next_route, next_minutes, deficit = None, None, None, None
        if case == "40-failed":
            view = api.answer(view, "B", "1")
            remaining, explanation = 25, ", B неверно"
            next_goal, next_route, next_minutes, deficit = "C", ["B", "C"], 35, 10
        if case == "40-reweighted":
            c_weight = 12
            view = api.edit(view, weighted_goals=[
                {"topic_id": "C", "weight": c_weight}, {"topic_id": "E", "weight": 9},
            ])
        yield comparison(
            f"weighted-{case}", "Оптимизация взвешенных целей",
            f"A–E, {budget} мин, вес C = {c_weight}, вес E = 9{explanation}",
            {
                "маршрут": list(route), "вес": weight, "минуты": minutes,
                "остаток": remaining, "остаток по плану": remaining - minutes,
                "исключены": excluded,
                "общие предпосылки": "B (15 мин, C, E)" if case == "60" else None,
                "ближайшая цель": next_goal, "её маршрут": next_route,
                "её общая стоимость": next_minutes, "её дефицит": deficit,
            },
            optimization_fields(view),
        )


def run_controls():
    with TemporaryDirectory() as directory:
        with TestClient(create_app(Path(directory) / "controls.sqlite3")) as client:
            api = ControlAPI(client)
            return [
                *fixed_and_adaptive(api), *recommendation_controls(api),
                *goal_controls(api), *optimization_controls(api),
            ]
