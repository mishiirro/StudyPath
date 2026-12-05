from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from .schemas import (
    CanonicalUUID, Dataset, DatasetId, Goal, Profile, Score, ScoreMap, StrictModel, TaskKind, Topic, TopicId,
)


def utc_timestamp(value: str) -> str:
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() != UTC.utcoffset(None):
        raise ValueError("Expected an ISO 8601 UTC timestamp")
    return value


Timestamp = Annotated[str, AfterValidator(utc_timestamp)]
Revision = Annotated[int, Field(ge=1)]


class DatasetList(StrictModel):
    datasets: list[Dataset]


class SessionRevision(StrictModel):
    session_id: CanonicalUUID
    revision: Revision


class Inputs(StrictModel):
    budget_minutes: int
    goal_topic_id: TopicId | None
    weighted_goals: list[Goal]


class Budget(StrictModel):
    total_minutes: int
    spent_minutes: int
    remaining_minutes: int


class TopicStatus(StrictModel):
    topic_id: TopicId
    score: Score
    mastered: bool
    lesson_available: bool
    blockers: list[Literal["mastered", "diagnostic_required", "missing_prerequisites", "over_budget"]]
    missing_prerequisite_ids: list[TopicId]
    extra_minutes: int


class Recommendation(StrictModel):
    topic_id: TopicId | None
    status: Literal["available", "all_mastered", "diagnostic_needed", "insufficient_budget", "prerequisites_unmet"]
    eligible_topic_ids: list[TopicId]
    diagnostic_topic_ids: list[TopicId]
    topic_statuses: list[TopicStatus]


class RecommendationView(SessionRevision):
    recommendation: Recommendation


class Step(StrictModel):
    topic_id: TopicId
    duration_minutes: int
    diagnostic_required: bool


class GoalPlan(StrictModel):
    goal_topic_id: TopicId
    status: Literal["already_mastered", "feasible", "insufficient_budget"]
    steps: list[Step]
    total_minutes: int
    shortfall_minutes: int


class GoalView(SessionRevision):
    plan: GoalPlan | None


class ExcludedGoal(StrictModel):
    topic_id: TopicId
    reason: Literal["over_budget", "not_in_optimal_set"]
    required_minutes: int
    shortfall_minutes: int


class SharedPrerequisite(StrictModel):
    topic_id: TopicId
    goal_ids: list[TopicId]
    duration_minutes: int


class NextReachableGoal(StrictModel):
    topic_id: TopicId
    additional_minutes: int
    total_minutes: int
    steps: list[Step]


class OptimizePlan(StrictModel):
    status: Literal["all_goals_reached", "partial", "none_achievable"]
    selected_goals: list[TopicId]
    excluded_goals: list[ExcludedGoal]
    steps: list[Step]
    total_minutes: int
    total_weight: int
    remaining_minutes: int
    shared_prerequisites: list[SharedPrerequisite]
    next_reachable_goal: NextReachableGoal | None


class OptimizeView(SessionRevision):
    plan: OptimizePlan | None


class PlacementQuestion(StrictModel):
    question_id: str
    topic_id: TopicId
    prompt: str
    options: Annotated[list[str], Field(min_length=2)]


class PlacementTest(StrictModel):
    questions: list[PlacementQuestion]


class PlacementTopic(StrictModel):
    topic_id: TopicId
    title: str
    correct: int
    total: int
    score: int


class PlacementMistake(PlacementQuestion):
    selected_option: int
    correct_option: int
    explanation: str


class PlacementStep(Step):
    instructions: str


class PlacementReport(StrictModel):
    correct: int
    total: int
    score: int
    topics: list[PlacementTopic]
    mistakes: list[PlacementMistake]
    steps: list[PlacementStep]
    total_minutes: int
    shortfall_minutes: int


class SessionView(SessionRevision):
    dataset_id: DatasetId
    mastery_threshold: Literal[70]
    created_at: Timestamp
    updated_at: Timestamp
    topics: list[Topic]
    scores: ScoreMap
    inputs: Inputs
    budget: Budget
    recommendation: Recommendation
    goal_plan: GoalPlan | None
    optimize_plan: OptimizePlan | None
    placement: PlacementReport | None = Field(default=None, exclude_if=lambda report: report is None)


class TaskView(SessionRevision):
    task_id: str
    topic_id: TopicId
    kind: TaskKind
    instructions: str | None
    prompt: str
    answer_kind: Literal["text"]
    cost_minutes: int


class CheckedAnswer(StrictModel):
    task_id: str
    topic_id: TopicId
    correct: bool
    explanation: str
    previous_score: Score
    score: Literal[0, 100]
    minutes_charged: int


class AnswerResult(CheckedAnswer):
    kind: TaskKind
    event_seq: int
    session: SessionView


class EventMeta(StrictModel):
    seq: int
    revision: Revision
    occurred_at: Timestamp
    budget: Budget


class SessionStarted(EventMeta):
    type: Literal["session_started"]
    dataset_id: DatasetId
    profile: Profile | Literal["placement"]
    reset_from_session_id: CanonicalUUID | None


class BudgetChange(StrictModel):
    field: Literal["budget_minutes"]
    before: int
    after: int


class GoalChange(StrictModel):
    field: Literal["goal_topic_id"]
    before: TopicId | None
    after: TopicId | None


class WeightsChange(StrictModel):
    field: Literal["weighted_goals"]
    before: list[Goal]
    after: list[Goal]


class ScoreChange(StrictModel):
    field: Literal["score"]
    topic_id: TopicId
    before: Score
    after: Score


class TopicChange(StrictModel):
    field: Literal["topic"]
    topic_id: TopicId
    before: Topic
    after: Topic


InputChange = Annotated[
    BudgetChange | GoalChange | WeightsChange | ScoreChange | TopicChange, Field(discriminator="field")
]


class InputsUpdated(EventMeta):
    type: Literal["inputs_updated"]
    changes: list[InputChange]


class Answered(EventMeta, CheckedAnswer):
    type: Literal["diagnostic_answered", "lesson_answered"]


HistoryEvent = Annotated[SessionStarted | InputsUpdated | Answered, Field(discriminator="type")]


class HistoryPage(SessionRevision):
    events: list[HistoryEvent]
    next_after_seq: int | None


class FieldError(StrictModel):
    path: str
    code: str
    message: str


class ErrorDetails(StrictModel):
    code: str
    message: str
    fields: list[FieldError]
    current_revision: Revision | None


class ErrorResponse(StrictModel):
    error: ErrorDetails
