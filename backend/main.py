import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from .catalog import REPORT_PATH, ROOT, load_datasets, load_tasks
from .db import Database
from .errors import ApiError, field_error, invalid_fields, pointer
from .http import JSONRoute, reject_duplicate_query_fields, reject_query_fields
from .placement import load_placement_bank
from .planning import CalculationError
from .reports import ExperimentPending, ExperimentReady, experiment_view
from .schemas import (
    CanonicalUUID, CreateSession, DatasetId, EditInputs, ResetSession, SubmitAnswer, SubmitPlacement, TopicId,
)
from .service import StudyService, WriteResult
from .views import (
    AnswerResult, DatasetList, ErrorResponse, GoalView, HistoryPage, OptimizeView,
    PlacementTest, RecommendationView, SessionView, TaskView,
)

logger = logging.getLogger(__name__)

ERROR_MODELS = {
    400: {"model": ErrorResponse, "description": "Некорректный JSON"},
    404: {"model": ErrorResponse, "description": "Ресурс не найден"},
    409: {"model": ErrorResponse, "description": "Конфликт запроса с состоянием попытки"},
    422: {"model": ErrorResponse, "description": "Некорректные поля запроса"},
    500: {"model": ErrorResponse, "description": "Ошибка сервера или расчёта"},
}
COMMON_ERRORS = {code: ERROR_MODELS[code] for code in (422, 500)}
READ_ERRORS = {404: ERROR_MODELS[404]}
TASK_ERRORS = {code: ERROR_MODELS[code] for code in (404, 409)}
CREATE_ERRORS = {code: ERROR_MODELS[code] for code in (400, 409)}
WRITE_ERRORS = {**CREATE_ERRORS, **READ_ERRORS}
router = APIRouter(
    prefix="/api/v1", route_class=JSONRoute, responses=COMMON_ERRORS,
    dependencies=[Depends(reject_query_fields)],
)
history_router = APIRouter(
    prefix="/api/v1", responses={**COMMON_ERRORS, **READ_ERRORS},
    dependencies=[Depends(reject_duplicate_query_fields)],
)

FIELD_ERRORS = {
    "missing": ("required", "Заполните обязательное поле"),
    "extra_forbidden": ("unknown_field", "Неизвестное поле"),
    "int_type": ("invalid_type", "Укажите целое число"),
    "int_parsing": ("invalid_type", "Укажите целое число"),
    "string_type": ("invalid_type", "Укажите строку"),
    "list_type": ("invalid_type", "Укажите массив"),
    "dict_type": ("invalid_type", "Укажите объект"),
    "greater_than_equal": ("out_of_range", "Минимальное значение {ge}"),
    "less_than_equal": ("out_of_range", "Максимальное значение {le}"),
    "string_pattern_mismatch": ("invalid_format", "Неверный формат значения"),
    "literal_error": ("invalid_value", "Выберите одно из допустимых значений"),
}


def get_service(request: Request) -> StudyService:
    return request.app.state.study_service


Service = Annotated[StudyService, Depends(get_service)]


class HistoryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    after_seq: Annotated[int, Field(ge=0)] = 0
    limit: Annotated[int, Field(ge=1, le=200)] = 50


def write_view(response: Response, result: WriteResult):
    response.status_code, body = result
    return body


@router.get("/datasets", response_model=DatasetList)
def datasets(service: Service):
    return service.dataset_views()


@router.get("/placement/{dataset_id}", response_model=PlacementTest)
def placement_test(dataset_id: DatasetId, service: Service):
    return service.placement_test(dataset_id)


@router.post("/placement/{dataset_id}", status_code=201, response_model=SessionView, responses=CREATE_ERRORS)
def submit_placement(dataset_id: DatasetId, body: SubmitPlacement, service: Service, response: Response):
    return write_view(response, service.submit_placement(dataset_id, body))


@router.post("/sessions", status_code=201, response_model=SessionView, responses=CREATE_ERRORS)
def create_session(body: CreateSession, service: Service, response: Response):
    return write_view(response, service.create(body))


@router.get("/sessions/{sid}", response_model=SessionView, responses=READ_ERRORS)
def session(sid: CanonicalUUID, service: Service):
    return service.state(sid).view()


@router.post("/sessions/{sid}/reset", status_code=201, response_model=SessionView, responses=WRITE_ERRORS)
def reset_session(sid: CanonicalUUID, body: ResetSession, service: Service, response: Response):
    return write_view(response, service.reset(sid, body))


@router.patch("/sessions/{sid}/inputs", response_model=SessionView, responses=WRITE_ERRORS)
def update_inputs(sid: CanonicalUUID, body: EditInputs, service: Service, response: Response):
    return write_view(response, service.edit(sid, body))


@router.get("/sessions/{sid}/diagnostics/tasks/{topic_id}", response_model=TaskView, responses=TASK_ERRORS)
def diagnostic_task(sid: CanonicalUUID, topic_id: TopicId, service: Service):
    return service.task_view(sid, topic_id, "diagnostic")


@router.post("/sessions/{sid}/diagnostics/answers", response_model=AnswerResult, responses=WRITE_ERRORS)
def diagnostic_answer(sid: CanonicalUUID, body: SubmitAnswer, service: Service, response: Response):
    return write_view(response, service.answer(sid, "diagnostic", body))


@router.get("/sessions/{sid}/lesson/tasks/{topic_id}", response_model=TaskView, responses=TASK_ERRORS)
def lesson_task(sid: CanonicalUUID, topic_id: TopicId, service: Service):
    return service.task_view(sid, topic_id, "lesson_check")


@router.post("/sessions/{sid}/lesson/answers", response_model=AnswerResult, responses=WRITE_ERRORS)
def lesson_answer(sid: CanonicalUUID, body: SubmitAnswer, service: Service, response: Response):
    return write_view(response, service.answer(sid, "lesson_check", body))


@router.get("/sessions/{sid}/recommendation", response_model=RecommendationView, responses=READ_ERRORS)
def recommendation(sid: CanonicalUUID, service: Service):
    state = service.state(sid)
    return {"session_id": sid, "revision": state.revision, "recommendation": state.recommendation()}


@router.get("/sessions/{sid}/plans/goal", response_model=GoalView, responses=READ_ERRORS)
def goal_plan(sid: CanonicalUUID, service: Service):
    state = service.state(sid)
    return {"session_id": sid, "revision": state.revision, "plan": state.goal_plan()}


@router.get("/sessions/{sid}/plans/optimize", response_model=OptimizeView, responses=READ_ERRORS)
def optimize_plan(sid: CanonicalUUID, service: Service):
    state = service.state(sid)
    return {"session_id": sid, "revision": state.revision, "plan": state.optimize_plan()}


@history_router.get("/sessions/{sid}/history", response_model=HistoryPage)
def session_history(sid: CanonicalUUID, query: Annotated[HistoryQuery, Query()], service: Service):
    return service.history_page(sid, query.after_seq, query.limit)


@router.get("/experiments", response_model=ExperimentReady | ExperimentPending)
def experiments(request: Request):
    return experiment_view(request.app.state.report_path)


def create_app(db_path: Path | None = None, report_path: Path = REPORT_PATH) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        presets = load_datasets()
        tasks = load_tasks(presets)
        placement_bank = load_placement_bank(presets)
        default_db = ROOT / "backend" / "studypath.sqlite3"
        database = Database(db_path or Path(os.getenv("STUDYPATH_DB_PATH", default_db)))
        app.state.study_service = StudyService(database, presets, tasks, placement_bank)
        app.state.report_path = report_path
        try:
            yield
        finally:
            database.close()

    app = FastAPI(title="StudyPath", version="1.0.0", lifespan=lifespan)
    app.include_router(router)
    app.include_router(history_router)

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError):
        return JSONResponse(error.body, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        issues = error.errors()
        if any(issue["type"] == "json_invalid" for issue in issues):
            return await api_error(request, ApiError(400, "invalid_json", "Тело запроса не является JSON"))
        if isinstance(error.body, dict) and isinstance(error.body.get("request_id"), str):
            conflict = await run_in_threadpool(
                get_service(request).invalid_request_conflict,
                request.path_params.get("sid"), error.body["request_id"],
            )
            if conflict is not None:
                return await api_error(request, conflict)
        fields = []
        for issue in issues:
            location = list(issue["loc"])
            if len(location) >= 4 and location[-1] == "[key]":
                location.pop()  # Pydantic labels errors in dictionary keys.
            if location and location[0] == "body":
                location.pop(0)
            code, message = FIELD_ERRORS.get(issue["type"], ("invalid_value", "Проверьте значение поля"))
            if issue["type"] in ("invalid_type", "out_of_range"):
                code, message = issue["type"], issue["msg"]
            fields.append(field_error(pointer(location), code, message.format(**(issue.get("ctx") or {}))))
        return await api_error(request, invalid_fields(*fields))

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        if error.status_code == 400:
            return await api_error(request, ApiError(400, "invalid_json", "Тело запроса не является JSON"))
        return await api_error(request, ApiError(error.status_code, "http_error", str(error.detail)))

    @app.exception_handler(CalculationError)
    async def calculation_error(request: Request, error: CalculationError):
        logger.error("Planning failed on %s", request.url.path, exc_info=error)
        return await api_error(request, ApiError(500, "calculation_error", "Не удалось рассчитать план"))

    @app.exception_handler(Exception)
    async def internal_error(request: Request, error: Exception):
        logger.error("Unhandled error on %s", request.url.path, exc_info=error)
        return await api_error(request, ApiError(500, "internal_error", "Внутренняя ошибка сервера"))

    return app


app = create_app()
