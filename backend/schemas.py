from typing import Annotated, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator
from pydantic_core import PydanticCustomError

MASTERY_THRESHOLD = 70
MAX_MINUTES = 10_080
TopicId = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{0,15}$")]
CanonicalUUID = Annotated[
    str, StringConstraints(pattern=r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
]
DatasetId = Literal["base-a-d", "extended-a-e"]
Profile = Literal["preset", "blank"]
Score = Annotated[int, Field(ge=0, le=100)] | None
ScoreMap = dict[TopicId, Score]
BudgetMinutes = Annotated[int, Field(ge=0, le=MAX_MINUTES)]
DurationMinutes = Annotated[int, Field(ge=1, le=MAX_MINUTES)]
TaskKind = Literal["diagnostic", "lesson_check"]
T = TypeVar("T")
# Default factories leave omitted PATCH values unset while the input schema stays non-null.
PatchField = Annotated[T, Field(default_factory=lambda: None)]


def title_length(value: str) -> str:
    if not 1 <= len(value.strip()) <= 120:
        raise PydanticCustomError("out_of_range", "Название должно содержать от 1 до 120 символов")
    return value


def answer_length(value: str) -> str:
    if not 1 <= len(value.strip()) <= 2_000:
        raise PydanticCustomError("out_of_range", "Ответ должен содержать от 1 до 2 000 символов")
    return value


Title = Annotated[str, AfterValidator(title_length)]
Answer = Annotated[str, AfterValidator(answer_length)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Goal(StrictModel):
    topic_id: TopicId
    weight: Annotated[int, Field(ge=1, le=1_000_000)]


class Topic(StrictModel):
    id: TopicId
    title: Title
    duration_minutes: DurationMinutes
    prerequisite_ids: list[TopicId]


class Dataset(StrictModel):
    id: DatasetId
    title: str
    mastery_threshold: Literal[70]
    topics: list[Topic]
    initial_scores: ScoreMap
    default_goals: list[Goal]


class CreateSession(StrictModel):
    request_id: CanonicalUUID
    dataset_id: DatasetId
    profile: Profile
    budget_minutes: BudgetMinutes


class SubmitPlacement(StrictModel):
    request_id: CanonicalUUID
    budget_minutes: BudgetMinutes
    answers: Annotated[dict[str, Annotated[int, Field(ge=0)]], Field(max_length=100)]


class Mutation(StrictModel):
    request_id: CanonicalUUID
    expected_revision: Annotated[int, Field(ge=1)]


class ResetSession(Mutation):
    profile: Profile
    budget_minutes: BudgetMinutes


def reject_null(value):
    if value is None:
        raise PydanticCustomError("invalid_type", "Укажите значение поля")
    return value


class TopicEdit(StrictModel):
    topic_id: TopicId
    title: PatchField[Title]
    duration_minutes: PatchField[DurationMinutes]
    prerequisite_ids: PatchField[list[TopicId]]

    _reject_null = field_validator("title", "duration_minutes", "prerequisite_ids", mode="before")(reject_null)


class EditInputs(Mutation):
    budget_minutes: PatchField[BudgetMinutes]
    topic_edits: PatchField[list[TopicEdit]]
    score_updates: PatchField[ScoreMap]
    goal_topic_id: TopicId | None = None
    weighted_goals: PatchField[list[Goal]]

    _reject_null = field_validator(
        "budget_minutes", "topic_edits", "score_updates", "weighted_goals", mode="before"
    )(reject_null)


class SubmitAnswer(Mutation):
    task_id: str
    answer: Answer


class Task(StrictModel):
    task_id: str
    topic_id: TopicId
    kind: TaskKind
    instructions: str | None
    prompt: str
    answer: Answer
    explanation: str
