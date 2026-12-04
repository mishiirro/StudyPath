# StudyPath — Адаптивный план подготовки

IT FEST 2026 / Co-Pilot, студенческая лига EdTech. StudyPath помогает студенту найти пробелы, выбрать занятие с учётом предпосылок и распределить ограниченное время между целями.

## Начало работы

В репозитории есть React-интерфейс с живым FastAPI, два учебных пресета и воспроизводимый эксперимент A/B/C.

### Запуск на Windows

1. Скачай архив проекта через **Code → Download ZIP** на GitHub и распакуй его.
2. Дважды нажми **`run.bat`** в корне распакованной папки. Для первого запуска на Windows x64 нужен интернет. Скрипт сам загрузит недостающие Node.js с npm и Python, проверит архивы и распакует их в `.runtime` рядом с проектом. Затем он автоматически подготовит зависимости, соберёт интерфейс и откроет приложение в браузере. Права администратора не требуются. [Node.js](https://nodejs.org/en/blog/release/v24.23.0) · [Python](https://github.com/astral-sh/python-build-standalone/releases/tag/20261124)

Держи окно запуска открытым во время работы. Если браузер не открылся, в окне будет адрес, обычно `http://127.0.0.1:8765/`. Для остановки нажми **Ctrl+C**. Попытки сохраняются в локальной SQLite в папке проекта. При повторном запуске используются уже подготовленные среды и зависимости.

Для разработки можно запускать компоненты отдельно. [Команды Backend](backend/README.md) · [Команды Frontend](frontend/README.md) · [Аудит по методичке](docs/AUDIT.md)

| Участник | Рабочая ветка | Область |
| --- | --- | --- |
| Ты | `feature/backend` | Backend, алгоритмы, данные, эксперименты |
| Друг | `feature/frontend` | Frontend, интерфейс, интеграция с API, показ результатов |

У каждого свой аккаунт Codex и своя копия репозитория. После клонирования выполни `git switch --track origin/feature/backend`, а друг — `git switch --track origin/feature/frontend`. Каждый передаёт своему Codex промпт для своей роли. Из рабочих веток открывайте PR в `develop`, а проверенную версию выпускайте через PR из `develop` в `main`. Перед синхронизацией сохраните свою работу. Обновить рабочую ветку можно командами `git fetch origin` и `git merge origin/develop`.

## Файлы команды

- [Правила для обоих Codex](AGENTS.md), [задача и критерии](docs/TASK.md), [архитектура](docs/ARCHITECTURE.md) и [API-контракт](docs/API_CONTRACT.md).
- [Промпт для backend](docs/prompts/BACKEND_CODEX.md) и [его прогресс](docs/BACKEND_PROGRESS.md).
- [Промпт для frontend](docs/prompts/FRONTEND_CODEX.md) и [его прогресс](docs/FRONTEND_PROGRESS.md).
- [Исходные наборы](data/README.md), [протокол эксперимента](experiments/README.md) и [контрольные сравнения](experiments/CONTROLS.md).
- [Оригинальная методичка Co-Pilot](docs/CoPilot-Student-Final-Balanced-2026%20%281%29.docx). Требования EdTech на стр. 4–7.

## Стек

Python, FastAPI, SQLAlchemy, SQLite, OR-Tools CP-SAT и Pytest для backend. React, TypeScript и Vite для frontend.
