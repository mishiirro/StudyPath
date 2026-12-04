from collections.abc import Callable

from sqlalchemy import insert, select, update
from sqlalchemy.engine import Connection

from .db import Database, history, receipts, sessions
from .errors import ApiError
from .placement import assess_placement
from .schemas import (
    CreateSession, Dataset, DatasetId, EditInputs, Mutation, Profile, ResetSession,
    SubmitAnswer, SubmitPlacement, Task, TaskKind,
)
from .state import SessionState, edit_inputs, utc_now
from .views import AnswerResult, PlacementReport, SessionView

WriteResult = tuple[int, SessionView | AnswerResult]


class StudyService:
    def __init__(self, db: Database, datasets, tasks, placement_bank):
        self.db = db
        self.datasets = datasets
        self.tasks = tasks
        self.placement_bank = placement_bank
        self.tasks_by_id = {task.task_id: task for task in tasks.values()}

    def dataset_views(self):
        return {"datasets": [dataset.model_dump() for dataset in self.datasets.values()]}

    @staticmethod
    def _state(connection: Connection, sid: str):
        snapshot = connection.scalar(select(sessions.c.snapshot).where(sessions.c.session_id == sid))
        if snapshot is None:
            raise ApiError(404, "session_not_found", "Попытка не найдена")
        return SessionState.model_validate(snapshot)

    def state(self, sid: str):
        with self.db.transaction() as connection:
            return self._state(connection, sid)

    @staticmethod
    def _check_revision(state: SessionState, mutation: Mutation):
        if mutation.expected_revision != state.revision:
            raise ApiError(409, "revision_conflict", "Попытка уже изменилась", revision=state.revision)

    @staticmethod
    def _receipt(connection: Connection, sid: str | None, request_id: str):
        scope = "create" if sid is None else sid
        return connection.execute(select(receipts).where(
            receipts.c.scope == scope, receipts.c.request_id == request_id
        )).one_or_none()

    @staticmethod
    def _request_conflict(state: SessionState | None):
        return ApiError(
            409, "request_id_conflict", "Этот ключ уже связан с другим запросом",
            revision=state.revision if state is not None else None,
        )

    def invalid_request_conflict(self, sid: str | None, request_id: str) -> ApiError | None:
        with self.db.transaction() as connection:
            if self._receipt(connection, sid, request_id) is None:
                return None
            state = self._state(connection, sid) if sid is not None else None
            return self._request_conflict(state)

    def _write(
        self, sid: str | None, operation: str, request: CreateSession | SubmitPlacement | Mutation,
        view_type: type[SessionView] | type[AnswerResult],
        action: Callable[[Connection, SessionState | None], tuple[int, dict]],
    ) -> WriteResult:
        scope = "create" if sid is None else sid
        payload = request.model_dump(exclude_unset=True)
        with self.db.transaction(write=True) as connection:
            state = self._state(connection, sid) if sid is not None else None
            saved = self._receipt(connection, sid, request.request_id)
            if saved is not None:
                if saved.operation != operation or saved.payload != payload:
                    raise self._request_conflict(state)
                return saved.response_status, view_type.model_validate(saved.response_body)
            if state is not None:
                self._check_revision(state, request)
            status, body = action(connection, state)
            view = view_type.model_validate(body)
            connection.execute(insert(receipts).values(
                scope=scope, request_id=request.request_id, operation=operation, payload=payload,
                response_status=status, response_body=view.model_dump(mode="json"),
            ))
            return status, view

    @staticmethod
    def _record(connection: Connection, state: SessionState, event: dict):
        seq = state.revision
        connection.execute(insert(history).values(session_id=state.session_id, seq=seq, event={
            "seq": seq, "revision": state.revision, "occurred_at": state.updated_at,
            **event, "budget": state.budget(),
        }))
        return seq

    def _start(
        self, connection: Connection, dataset: Dataset, profile: Profile, budget: int,
        reset_from: str | None = None, placement: PlacementReport | None = None,
    ) -> tuple[int, dict]:
        state = SessionState.start(dataset, profile, budget)
        if placement is not None:
            state.placement = placement
            state.scores = {topic.topic_id: topic.score for topic in placement.topics}
        connection.execute(insert(sessions).values(
            session_id=state.session_id, snapshot=state.model_dump()
        ))
        self._record(connection, state, {
            "type": "session_started", "dataset_id": dataset.id,
            "profile": "placement" if placement is not None else profile,
            "reset_from_session_id": reset_from,
        })
        return 201, state.view()

    def create(self, request: CreateSession) -> WriteResult:
        return self._write(None, "create", request, SessionView, lambda connection, _state: self._start(
            connection, self.datasets[request.dataset_id], request.profile, request.budget_minutes
        ))

    def placement_test(self, dataset_id: DatasetId):
        return {"questions": [question.public_fields() for question in self.placement_bank[dataset_id]]}

    def submit_placement(self, dataset_id: DatasetId, request: SubmitPlacement) -> WriteResult:
        def start_assessed_attempt(connection, _state):
            dataset = self.datasets[dataset_id]
            report = assess_placement(
                dataset, self.placement_bank[dataset_id], request.answers, request.budget_minutes, self.tasks
            )
            return self._start(connection, dataset, "blank", request.budget_minutes, placement=report)

        return self._write(None, f"placement:{dataset_id}", request, SessionView, start_assessed_attempt)

    def reset(self, sid: str, request: ResetSession) -> WriteResult:
        def reset_attempt(connection, state):
            return self._start(
                connection, self.datasets[state.dataset_id], request.profile, request.budget_minutes, sid
            )

        return self._write(sid, "reset", request, SessionView, reset_attempt)

    def _save_change(self, connection: Connection, state: SessionState, event: dict):
        state.revision += 1
        state.updated_at = utc_now()
        connection.execute(update(sessions).where(sessions.c.session_id == state.session_id).values(
            snapshot=state.model_dump()
        ))
        return self._record(connection, state, event)

    def edit(self, sid: str, request: EditInputs) -> WriteResult:
        def apply_edit(connection, state):
            changes = edit_inputs(state, request)
            self._save_change(connection, state, {"type": "inputs_updated", "changes": changes})
            return 200, state.view()

        return self._write(sid, "edit_inputs", request, SessionView, apply_edit)

    @staticmethod
    def _task_cost(state: SessionState, task: Task):
        if task.kind == "diagnostic":
            if state.scores[task.topic_id] is None:
                return 0
            message = "Тема уже диагностирована"
        else:
            if task.topic_id in state.recommendation()["eligible_topic_ids"]:
                return next(topic.duration_minutes for topic in state.topics if topic.id == task.topic_id)
            message = "Занятие сейчас недоступно"
        raise ApiError(409, "task_unavailable", message, revision=state.revision)

    def task_view(self, sid: str, topic_id: str, kind: TaskKind):
        state = self.state(sid)
        if topic_id not in state.scores:
            raise ApiError(404, "topic_not_found", "Тема не найдена")
        task = self.tasks[topic_id, kind]
        return {
            "session_id": sid, "revision": state.revision,
            **task.model_dump(exclude={"answer", "explanation"}),
            "answer_kind": "text", "cost_minutes": self._task_cost(state, task),
        }

    def answer(self, sid: str, kind: TaskKind, request: SubmitAnswer) -> WriteResult:
        def apply_answer(connection, state):
            task = self.tasks_by_id.get(request.task_id)
            if task is None or task.kind != kind or task.topic_id not in state.scores:
                raise ApiError(404, "task_not_found", "Задание не найдено")
            cost = self._task_cost(state, task)
            correct = request.answer.strip() == task.answer
            details = {
                "task_id": task.task_id, "topic_id": task.topic_id, "correct": correct,
                "previous_score": state.scores[task.topic_id], "score": 100 if correct else 0,
                "explanation": task.explanation, "minutes_charged": cost,
            }
            state.scores[task.topic_id] = details["score"]
            state.spent_minutes += cost
            event_type = "diagnostic_answered" if kind == "diagnostic" else "lesson_answered"
            seq = self._save_change(connection, state, {"type": event_type, **details})
            return 200, {
                **details, "kind": kind, "event_seq": seq, "session": state.view(),
            }

        return self._write(sid, kind, request, AnswerResult, apply_answer)

    def history_page(self, sid: str, after_seq: int, limit: int):
        with self.db.transaction() as connection:
            state = self._state(connection, sid)
            events = []
            if after_seq < state.revision:
                events = list(connection.scalars(select(history.c.event).where(
                    history.c.session_id == sid, history.c.seq > after_seq
                ).order_by(history.c.seq).limit(limit + 1)))
        return {
            "session_id": sid, "revision": state.revision, "events": events[:limit],
            "next_after_seq": events[limit - 1]["seq"] if len(events) > limit else None,
        }
