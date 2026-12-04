# Backend

Зона ответственности участника в ветке `feature/backend`. Начни с [задачи](../docs/TASK.md), [контракта](../docs/API_CONTRACT.md) и [промпта](../docs/prompts/BACKEND_CODEX.md).

## Запуск из корня репозитория

Используй Python 3.12. В PowerShell выполни следующие команды.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
.venv/Scripts/python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

На Linux и macOS создай окружение через `python3.12 -m venv .venv` и используй `.venv/bin/python` в следующих командах.

Запрос `GET /api/v1/datasets` проверяет запуск API. Интерактивная документация находится в Swagger UI. Для прокси Vite используй адрес `http://127.0.0.1:8000`. [Пресеты](http://127.0.0.1:8000/api/v1/datasets) · [Swagger UI](http://127.0.0.1:8000/docs)

По умолчанию SQLite создаёт `backend/studypath.sqlite3` при старте. Для отдельного файла установи переменную окружения `STUDYPATH_DB_PATH` перед запуском. Тесты используют временные базы.

## Проверки

```powershell
.venv/Scripts/python.exe -m pytest -q backend/tests
.venv/Scripts/python.exe -m pip check
```

Стенд сравнения запускается отдельно. `GET /api/v1/experiments` выдаёт опубликованный отчёт. [Команда воспроизведения](../experiments/README.md#воспроизведение)
