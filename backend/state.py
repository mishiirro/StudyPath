from datetime import UTC, datetime
from uuid import uuid4

from .catalog import graph_cycle, sorted_goals
from .errors import field_error, invalid_fields, pointer
from .planning import optimize, plan_goal
from .recommendations import recommend
from .schemas import (
    MASTERY_THRESHOLD, Dataset, DatasetId, EditInputs, Goal, Profile, ScoreMap, StrictModel, Topic,
)
from .views import PlacementReport


def utc_now():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class SessionState(StrictModel):
    session_id: str
    dataset_id: DatasetId
    revision: int
    created_at: str
    updated_at: str
    topics: list[Topic]
    scores: ScoreMap
    budget_minutes: int
    spent_minutes: int
    goal_topic_id: str | None
    weighted_goals: list[Goal]
    placement: PlacementReport | None = None

    @classmethod
    def start(cls, dataset: Dataset, profile: Profile, budget: int):
        now = utc_now()
        return cls(
            session_id=str(uuid4()),
            dataset_id=dataset.id,
            revision=1,
            created_at=now,
            updated_at=now,
            topics=[topic.model_copy(deep=True) for topic in dataset.topics],
            scores={
                topic.id: dataset.initial_scores[topic.id] if profile == "preset" else None
                for topic in dataset.topics
            },
            budget_minutes=budget,
            spent_minutes=0,
            goal_topic_id=None,
            weighted_goals=list(dataset.default_goals),
        )

    @property
    def remaining(self):
        return self.budget_minutes - self.spent_minutes

    def budget(self):
        return {
            "total_minutes": self.budget_minutes,
            "spent_minutes": self.spent_minutes,
            "remaining_minutes": self.remaining,
        }

    def recommendation(self):
        return recommend(self.topics, self.scores, self.remaining)

    def goal_plan(self):
        if self.goal_topic_id is None:
            return None
        return plan_goal(self.topics, self.scores, self.remaining, self.goal_topic_id)

    def optimize_plan(self):
        if not self.weighted_goals:
            return None
        return optimize(self.topics, self.scores, self.remaining, self.weighted_goals)

    def view(self):
        return {
            "session_id": self.session_id,
            "dataset_id": self.dataset_id,
            "revision": self.revision,
            "mastery_threshold": MASTERY_THRESHOLD,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "topics": [topic.model_dump() for topic in self.topics],
            "scores": self.scores,
            "inputs": {
                "budget_minutes": self.budget_minutes,
                "goal_topic_id": self.goal_topic_id,
                "weighted_goals": [goal.model_dump() for goal in self.weighted_goals],
            },
            "budget": self.budget(),
            "recommendation": self.recommendation(),
            "goal_plan": self.goal_plan(),
            "optimize_plan": self.optimize_plan(),
            "placement": self.placement,
        }


def edit_inputs(state: SessionState, edit: EditInputs) -> list[dict]:
    topics = {topic.id: topic for topic in state.topics}
    fields = []
    changes = []
    seen_edits = set()
    prerequisite_paths = {}
    for index, topic_edit in enumerate(edit.topic_edits or []):
        topic_id = topic_edit.topic_id
        id_path = f"/topic_edits/{index}/topic_id"
        if topic_id not in topics:
            fields.append(field_error(id_path, "unknown_topic", "Тема отсутствует в наборе"))
            continue
        if topic_id in seen_edits:
            fields.append(field_error(id_path, "duplicate", "Тема уже указана в списке правок"))
            continue
        seen_edits.add(topic_id)
        updates = topic_edit.model_dump(exclude_unset=True, exclude={"topic_id"})
        if "title" in updates:
            updates["title"] = updates["title"].strip()
        if topic_edit.prerequisite_ids is not None:
            path = f"/topic_edits/{index}/prerequisite_ids"
            prerequisite_paths[topic_id] = path
            prerequisites = topic_edit.prerequisite_ids
            if len(set(prerequisites)) != len(prerequisites):
                fields.append(field_error(path, "duplicate", "Предпосылки не должны повторяться"))
            for position, prerequisite in enumerate(prerequisites):
                if prerequisite == topic_id:
                    fields.append(field_error(f"{path}/{position}", "cycle", "Тема зависит от себя"))
                elif prerequisite not in topics:
                    fields.append(field_error(
                        f"{path}/{position}", "unknown_topic", "Предпосылка отсутствует в наборе"
                    ))
            updates["prerequisite_ids"] = sorted(prerequisites)
        before = topics[topic_id]
        after = before.model_copy(update=updates)
        if before != after:
            topics[topic_id] = after
            changes.append({
                "field": "topic", "topic_id": topic_id,
                "before": before.model_dump(), "after": after.model_dump(),
            })

    scores = state.scores.copy()
    for topic_id, score in (edit.score_updates or {}).items():
        if topic_id not in topics:
            fields.append(field_error(
                pointer(("score_updates", topic_id)), "unknown_topic", "Тема отсутствует в наборе"
            ))
        elif scores[topic_id] != score:
            changes.append({"field": "score", "topic_id": topic_id, "before": scores[topic_id], "after": score})
            scores[topic_id] = score

    budget = state.budget_minutes if edit.budget_minutes is None else edit.budget_minutes
    goal = edit.goal_topic_id if "goal_topic_id" in edit.model_fields_set else state.goal_topic_id
    goals = state.weighted_goals if edit.weighted_goals is None else sorted_goals(edit.weighted_goals)
    if budget < state.spent_minutes:
        fields.append(field_error(
            "/budget_minutes", "below_spent", f"Уже потрачено {state.spent_minutes} мин"
        ))
    if goal is not None and goal not in topics:
        fields.append(field_error("/goal_topic_id", "unknown_topic", "Цель отсутствует в наборе"))
    seen_goals = set()
    for index, entry in enumerate(edit.weighted_goals or []):
        path = f"/weighted_goals/{index}/topic_id"
        if entry.topic_id not in topics:
            fields.append(field_error(path, "unknown_topic", "Цель отсутствует в наборе"))
        if entry.topic_id in seen_goals:
            fields.append(field_error(path, "duplicate", "Цель уже указана в списке"))
        seen_goals.add(entry.topic_id)

    next_topics = list(topics.values())
    cycle = graph_cycle(next_topics)
    if len(cycle) > 2:
        for topic_id in sorted(set(cycle) & prerequisite_paths.keys()):
            fields.append(field_error(
                prerequisite_paths[topic_id], "cycle", "Цикл зависимостей " + " → ".join(cycle)
            ))
    if fields:
        raise invalid_fields(*fields)

    for name, before, after in (
        ("budget_minutes", state.budget_minutes, budget),
        ("goal_topic_id", state.goal_topic_id, goal),
        ("weighted_goals", [item.model_dump() for item in state.weighted_goals],
         [item.model_dump() for item in goals]),
    ):
        if before != after:
            changes.append({"field": name, "before": before, "after": after})
    if not changes:
        raise invalid_fields(field_error("", "no_change", "Измените хотя бы одно поле"))

    state.topics = next_topics
    state.scores = scores
    state.budget_minutes = budget
    state.goal_topic_id = goal
    state.weighted_goals = goals
    return changes
