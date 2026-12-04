from hashlib import sha256
from itertools import product
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .catalog import EXPERIMENT_INPUT_PATH, read_experiment_inputs
from .errors import ApiError
from .schemas import BudgetMinutes, StrictModel, TopicId
from .views import Timestamp

SCENARIOS = ("original", "budget_minus_5", "first_c_lesson_failed")
Mode = Literal["A", "B", "C"]
Scenario = Literal["original", "budget_minus_5", "first_c_lesson_failed"]
NonnegativeInt = Annotated[int, Field(ge=0)]


class ExperimentPlan(StrictModel):
    step_topic_ids: list[TopicId]
    achieved_goal_ids: list[TopicId]
    total_weight: NonnegativeInt
    total_minutes: NonnegativeInt


class ExperimentMetrics(StrictModel):
    valid: bool
    weight_gap: int
    minutes_gap_at_equal_weight: int | None
    matches_oracle: bool
    runtime_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)]


class ExperimentRun(StrictModel):
    profile_id: str
    scenario: Scenario
    mode: Mode
    budget_minutes: BudgetMinutes
    failed_topic_id: TopicId | None
    failure_cost_minutes: BudgetMinutes
    expected: ExperimentPlan
    actual: ExperimentPlan
    metrics: ExperimentMetrics


class ExperimentSummary(StrictModel):
    mode: Mode
    run_count: NonnegativeInt
    valid_count: NonnegativeInt
    matched_oracle_count: NonnegativeInt


class ControlComparison(StrictModel):
    id: str
    title: str
    input_summary: str
    expected_summary: str
    actual_summary: str
    passed: bool
    expected_completed_lessons: NonnegativeInt | None
    actual_completed_lessons: NonnegativeInt | None


class ExperimentFinding(StrictModel):
    profile_id: str
    scenario: Scenario
    explanation: Annotated[str, StringConstraints(min_length=1)]


class ExperimentReport(StrictModel):
    generated_at: Timestamp
    input_revision: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    profiles: Annotated[list[str], Field(min_length=4, max_length=4)]
    runs: Annotated[list[ExperimentRun], Field(min_length=36, max_length=36)]
    summaries: Annotated[list[ExperimentSummary], Field(min_length=3, max_length=3)]
    controls: Annotated[list[ControlComparison], Field(min_length=1)]
    findings: Annotated[list[ExperimentFinding], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_matrix(self):
        actual_keys = [(run.profile_id, run.scenario, run.mode) for run in self.runs]
        if len(set(self.profiles)) != 4 or actual_keys != list(product(self.profiles, SCENARIOS, "ABC")):
            raise ValueError("Expected four distinct profiles with all scenarios and modes in order")
        if any(finding.profile_id not in self.profiles for finding in self.findings):
            raise ValueError("Experiment findings must refer to a reported profile")
        if len({control.id for control in self.controls}) != len(self.controls):
            raise ValueError("Control comparisons must have unique IDs")

        for mode, summary in zip("ABC", self.summaries, strict=True):
            runs = [run for run in self.runs if run.mode == mode]
            if (
                summary.mode != mode or summary.run_count != len(runs)
                or summary.valid_count != sum(run.metrics.valid for run in runs)
                or summary.matched_oracle_count != sum(run.metrics.matches_oracle for run in runs)
            ):
                raise ValueError(f"Incorrect experiment summary for mode {mode}")
        return self


class ExperimentPending(StrictModel):
    status: Literal["pending"]
    report: None


class ExperimentReady(StrictModel):
    status: Literal["ready"]
    report: ExperimentReport


def experiment_view(report_path: Path) -> ExperimentPending | ExperimentReady:
    try:
        raw = report_path.read_bytes()
    except FileNotFoundError:
        return ExperimentPending(status="pending", report=None)

    try:
        report = ExperimentReport.model_validate_json(raw)
        source_revision = sha256(read_experiment_inputs(EXPERIMENT_INPUT_PATH)).hexdigest()
        if report.input_revision != source_revision:
            raise ValueError("The report input revision differs from the current experiment inputs")
    except (ValueError, OSError) as error:
        raise ApiError(500, "internal_error", "Не удалось прочитать отчёт эксперимента") from error
    return ExperimentReady(status="ready", report=report)
