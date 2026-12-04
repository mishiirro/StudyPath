import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from .catalog import REPORT_PATH, ROOT, load_datasets, load_tasks
from .db import Database
from .errors import ApiError, field_error, invalid_fields, pointer
from .planning import CalculationError
from .schemas import CanonicalUUID, CreateSession, EditInputs, ResetSession, SubmitAnswer, TopicId
from .service import Response, StudyService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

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


def json_result(result: Response):
    status, body = result
    return JSONResponse(body, status_code=status)


@router.get("/datasets")
def datasets(service: Service):
    return service.dataset_views()


@router.post("/sessions", status_code=201)
def create_session(body: CreateSession, service: Service):
    return json_result(service.create(body))


@router.get("/sessions/{sid}")
def session(sid: CanonicalUUID, service: Service):
    return service.state(sid).view()


@router.post("/sessions/{sid}/reset", status_code=201)
def reset_session(sid: CanonicalUUID, body: ResetSession, service: Service):
    return json_result(service.reset(sid, body))


@router.patch("/sessions/{sid}/inputs")
def update_inputs(sid: CanonicalUUID, body: EditInputs, service: Service):
    return json_result(service.edit(sid, body))


@router.get("/sessions/{sid}/diagnostics/tasks/{topic_id}")
def diagnostic_task(sid: CanonicalUUID, topic_id: TopicId, service: Service):
    return service.task_view(sid, topic_id, "diagnostic")


@router.post("/sessions/{sid}/diagnostics/answers")
def diagnostic_answer(sid: CanonicalUUID, body: SubmitAnswer, service: Service):
    return json_result(service.answer(sid, "diagnostic", body))


@router.get("/sessions/{sid}/lesson/tasks/{topic_id}")
def lesson_task(sid: CanonicalUUID, topic_id: TopicId, service: Service):
    return service.task_view(sid, topic_id, "lesson_check")


@router.post("/sessions/{sid}/lesson/answers")
def lesson_answer(sid: CanonicalUUID, body: SubmitAnswer, service: Service):
    return json_result(service.answer(sid, "lesson_check", body))


@router.get("/sessions/{sid}/recommendation")
def recommendation(sid: CanonicalUUID, service: Service):
    state = service.state(sid)
    return {"session_id": sid, "revision": state.revision, "recommendation": state.recommendation()}


@router.get("/sessions/{sid}/plans/goal")
def goal_plan(sid: CanonicalUUID, service: Service):
    state = service.state(sid)
    return {"session_id": sid, "revision": state.revision, "plan": state.goal_plan()}


@router.get("/sessions/{sid}/plans/optimize")
def optimize_plan(sid: CanonicalUUID, service: Service):
    state = service.state(sid)
    return {"session_id": sid, "revision": state.revision, "plan": state.optimize_plan()}


@router.get("/sessions/{sid}/history")
def session_history(sid: CanonicalUUID, query: Annotated[HistoryQuery, Query()], service: Service):
    return service.history_page(sid, query.after_seq, query.limit)


@router.get("/experiments")
def experiments(request: Request):
    try:
        report = json.loads(request.app.state.report_path.read_bytes())
    except FileNotFoundError:
        return {"status": "pending", "report": None}
    return {"status": "ready", "report": report}


def create_app(db_path: Path | None = None, report_path: Path = REPORT_PATH) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        presets = load_datasets()
        tasks = load_tasks(presets)
        default_db = ROOT / "backend" / "studypath.sqlite3"
        database = Database(db_path or Path(os.getenv("STUDYPATH_DB_PATH", default_db)))
        app.state.study_service = StudyService(database, presets, tasks)
        app.state.report_path = report_path
        try:
            yield
        finally:
            database.close()

    app = FastAPI(title="StudyPath", version="1.0.0", lifespan=lifespan)
    app.include_router(router)

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError):
        return JSONResponse(error.body, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        issues = error.errors()
        if any(issue["type"] == "json_invalid" for issue in issues):
            return await api_error(request, ApiError(400, "invalid_json", "Тело запроса не является JSON"))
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
