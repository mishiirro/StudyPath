# Backend Study Path

FastAPI обслуживает сессии, диагностику, оптимизацию и готовый отчёт экспериментов. Для полного запуска на Windows используй `run.bat` из корня. Ниже приведён раздельный запуск для разработки. [Задача](../docs/TASK.md) · [API v1](../docs/API_CONTRACT.md)

## Запуск из корня репозитория

Используй Python 3.12. Для воспроизведения тестов установи зависимости из `requirements-dev.txt`. В PowerShell выполни следующие команды.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
.venv/Scripts/python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

На Linux и macOS создай окружение через `python3.12 -m venv .venv` и используй `.venv/bin/python` в следующих командах.

Интерактивная документация показывает формы успешных ответов и общий формат ошибок. Для прокси Vite используй адрес `http://127.0.0.1:8000`. [Пресеты](http://127.0.0.1:8000/api/v1/datasets) · [Swagger UI](http://127.0.0.1:8000/docs)

По умолчанию SQLite создаёт `backend/studypath.sqlite3` при старте. Чтобы использовать отдельную базу для демонстрации, задай полный путь перед запуском Uvicorn в том же терминале.

```powershell
$env:STUDYPATH_DB_PATH = Join-Path $env:TEMP 'studypath-demo.sqlite3'
```

Запусти Uvicorn с тем же путём к SQLite, чтобы открыть сохранённые попытки после перезапуска. Тесты используют собственные временные базы.

## Проверка по HTTP

В другом терминале получи пресеты и создай расширенную попытку с бюджетом 40 минут.

```powershell
$studyPathApi = 'http://127.0.0.1:8000/api/v1'
Invoke-RestMethod "$studyPathApi/datasets"

$createBody = @{
    request_id = (New-Guid).Guid
    dataset_id = 'extended-a-e'
    profile = 'preset'
    budget_minutes = 40
} | ConvertTo-Json
$attempt = Invoke-RestMethod "$studyPathApi/sessions" -Method Post -ContentType 'application/json' -Body $createBody
$attempt.optimize_plan
(Invoke-RestMethod "$studyPathApi/experiments").report.summaries
```

Ожидаемый маршрут для этой попытки — B → D → E за 40 минут с весом 9. Чтобы воспроизвести неверный ответ на B, получи задание и отправь ответ `1` с его ревизией и новым ключом.

```powershell
$attemptUrl = "$studyPathApi/sessions/$($attempt.session_id)"
$task = Invoke-RestMethod "$attemptUrl/lesson/tasks/B"
$answerBody = @{
    request_id = (New-Guid).Guid
    expected_revision = $task.revision
    task_id = $task.task_id
    answer = '1'
} | ConvertTo-Json
$result = Invoke-RestMethod "$attemptUrl/lesson/answers" -Method Post -ContentType 'application/json' -Body $answerBody
$result.session.optimize_plan
Invoke-RestMethod "$attemptUrl/history"
```

После ответа останется 25 минут, а ближайший маршрут B → C стоит 35 минут. Повтор отправки того же `$answerBody` вернёт сохранённый ответ с тем же номером события.

## Проверки

```powershell
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m compileall -q backend experiments
$auditOutput = Join-Path $env:TEMP ('studypath-audit-' + (New-Guid).Guid)
.venv/Scripts/python.exe -m experiments.run --output-dir "$auditOutput"
```

`GET /api/v1/experiments` выдаёт опубликованный файл `experiments/results/report.json`. При отсутствии файла сервер возвращает `pending`. Если изменились входы эксперимента, выполни `.venv/Scripts/python.exe -m experiments.run`, чтобы пересоздать опубликованный отчёт. Кнопка «Обновить отчёт» в интерфейсе перечитывает JSON, который отдаёт API. Финальная сверка приведена в [аудите](../docs/AUDIT.md). [Протокол эксперимента](../experiments/README.md#воспроизведение) · [Аудит backend](../docs/BACKEND_PROGRESS.md#аудит-backend-по-методичке-edtech)
