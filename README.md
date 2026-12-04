# StudyPath — Адаптивный план подготовки

IT FEST 2026 / Co-Pilot, студенческая лига EdTech. StudyPath помогает студенту найти пробелы, выбрать занятие с учётом предпосылок и распределить ограниченное время между целями.

## Открыть демо

**[Открыть StudyPath в браузере](https://mishiirro.github.io/StudyPath/)** — скачивать проект и устанавливать программы не нужно. Демо работает на учебных данных, сохраняет попытки в браузере и отмечено в интерфейсе как демо-режим; Backend и общий аккаунт не используются.

### Запустить локально

Если нужен локальный запуск, скачай репозиторий через **Code → Download ZIP**, распакуй его и дважды нажми **`run.bat`**. Для первого запуска Windows x64 потребуется интернет: скрипт автоматически подготовит необходимые среды и откроет приложение с локальным FastAPI. Установка в систему и права администратора не требуются.

Для локальной разработки с Backend доступны отдельные инструкции: [Backend](backend/README.md) · [Frontend](frontend/README.md) · [аудит по методичке](docs/AUDIT.md).

Оставь окно запуска открытым. Для остановки нажми **Ctrl+C**. Попытки сохраняются локально. Чтобы получить план по итогам общего теста, выбери на стартовом экране «Входной тест».

| Участник | Рабочая ветка | Область |
| --- | --- | --- |
| Ты | `feature/backend` | Backend, алгоритмы, данные, эксперименты |
| Друг | `feature/frontend` | Frontend, интерфейс, интеграция с API, показ результатов |

У каждого свой аккаунт Codex и своя копия репозитория. После клонирования выполни `git switch --track origin/feature/backend`, а друг — `git switch --track origin/feature/frontend`. Каждый передаёт своему Codex промпт для своей роли. Из рабочих веток открывайте PR в `develop`, а проверенную версию выпускайте через PR из `develop` в `main`. Перед синхронизацией сохраните свою работу. Обновить рабочую ветку можно командами `git fetch origin` и `git merge origin/develop`.

## Файлы команды

- [Точка продолжения](docs/HANDOFF.md) и [журнал ИИ](docs/AI_JOURNAL.md).

- [Правила для обоих Codex](AGENTS.md), [задача и критерии](docs/TASK.md), [архитектура](docs/ARCHITECTURE.md) и [API-контракт](docs/API_CONTRACT.md).
- [Промпт для backend](docs/prompts/BACKEND_CODEX.md) и [его прогресс](docs/BACKEND_PROGRESS.md).
- [Промпт для frontend](docs/prompts/FRONTEND_CODEX.md) и [его прогресс](docs/FRONTEND_PROGRESS.md).
- [Исходные наборы](data/README.md), [протокол эксперимента](experiments/README.md) и [контрольные сравнения](experiments/CONTROLS.md).
- [Оригинальная методичка Co-Pilot](docs/CoPilot-Student-Final-Balanced-2026%20%281%29.docx). Требования EdTech на стр. 4–7.

## Стек

Python, FastAPI, SQLAlchemy, SQLite, OR-Tools CP-SAT и Pytest для backend. React, TypeScript и Vite для frontend.
