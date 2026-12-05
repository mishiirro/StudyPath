# API-контракт v1

Финальная версия Study Path использует базовый путь `/api/v1`. Запросы и ответы используют JSON UTF-8. Успешные ответы ниже содержат указанный объект. Ошибки используют общий конверт. Названия полей приведены в `snake_case`.

## Общие типы

`number` в схемах означает целое число, кроме явно отмеченного времени работы `runtime_ms`. Балл в диапазоне 0–100, `null` означает неизвестный балл. Оценка `>= 70` означает освоение. Длительность занятия от 1 до 10 080 минут, бюджет от 0 до 10 080 минут, вес от 1 до 1 000 000. `TopicId` — строка из 1–16 символов `A–Z`, цифр и знака подчёркивания, начинается с буквы. Порядок ID — лексикографический ASCII. UUID в канонической строковой форме, время в ISO 8601 UTC. Пробелы по краям заголовков тем удаляются. Ответы проверяются после удаления пробелов по краям с учётом регистра.

В описаниях запросов `?` означает, что поле можно опустить. Иные поля обязательны, включая поля ответа с типом `null`. Сервер отклоняет неизвестные поля запроса. Суффикс `[]` означает массив. Пустые коллекции в ответах представлены `[]`.

```ts
type Id = string
type TopicId = string
type Timestamp = string
type Score = number | null
type DatasetId = "base-a-d" | "extended-a-e"
type ScoreMap = Record<TopicId, Score>
type Goal = { topic_id: TopicId; weight: number }
type Topic = {
  id: TopicId; title: string; duration_minutes: number; prerequisite_ids: TopicId[]
}
type Dataset = {
  id: DatasetId; title: string; mastery_threshold: 70; topics: Topic[]
  initial_scores: ScoreMap; default_goals: Goal[]
}
type Inputs = {
  budget_minutes: number; goal_topic_id: TopicId | null; weighted_goals: Goal[]
}
type Budget = {
  total_minutes: number; spent_minutes: number; remaining_minutes: number
}
type TopicStatus = {
  topic_id: TopicId; score: Score; mastered: boolean; lesson_available: boolean
  blockers: ("mastered" | "diagnostic_required" | "missing_prerequisites" | "over_budget")[]
  missing_prerequisite_ids: TopicId[]
  extra_minutes: number
}
type Recommendation = {
  topic_id: TopicId | null
  status: "available" | "all_mastered" | "diagnostic_needed" | "insufficient_budget"
    | "prerequisites_unmet"
  eligible_topic_ids: TopicId[]; diagnostic_topic_ids: TopicId[]
  topic_statuses: TopicStatus[]
}
type Step = {
  topic_id: TopicId; duration_minutes: number; diagnostic_required: boolean
}
type GoalPlan = {
  goal_topic_id: TopicId
  status: "already_mastered" | "feasible" | "insufficient_budget"
  steps: Step[]; total_minutes: number; shortfall_minutes: number
}
type ExcludedGoal = {
  topic_id: TopicId; reason: "over_budget" | "not_in_optimal_set"
  required_minutes: number; shortfall_minutes: number
}
type OptimizePlan = {
  status: "all_goals_reached" | "partial" | "none_achievable"
  selected_goals: TopicId[]; excluded_goals: ExcludedGoal[]
  steps: Step[]; total_minutes: number; total_weight: number; remaining_minutes: number
  shared_prerequisites: {
    topic_id: TopicId; goal_ids: TopicId[]; duration_minutes: number
  }[]
  next_reachable_goal: {
    topic_id: TopicId; additional_minutes: number; total_minutes: number; steps: Step[]
  } | null
}
type SessionView = {
  session_id: Id; dataset_id: DatasetId; revision: number; mastery_threshold: 70
  created_at: Timestamp; updated_at: Timestamp; topics: Topic[]; scores: ScoreMap
  inputs: Inputs; budget: Budget; recommendation: Recommendation
  goal_plan: GoalPlan | null; optimize_plan: OptimizePlan | null
  placement?: PlacementReport
}
type Mutation = { request_id: Id; expected_revision: number }
```

`topics`, `diagnostic_topic_ids`, `topic_statuses`, `prerequisite_ids` и списки целей в ответе сортируются по ID. `eligible_topic_ids` — по баллу, длительности и ID. `score`, `mastered` и `lesson_available` в статусе темы описывают текущее состояние, а поля плана — прогноз. Списки в планах содержат топологически упорядоченные шаги.

## Формат исходных наборов

Пресеты в `data/base-a-d.json` и `data/extended-a-e.json` имеют тип `Dataset`. `initial_scores` включает каждый ID ровно один раз. Граф ацикличен, ссылки относятся к темам набора. Тема без предпосылок получает `[]`. Длительность включает занятие и короткую проверку. `data/experiment-profiles.json` хранит отдельные авторские входы из 6–10 тем с баллами, целями и исходным бюджетом. Эти профили используются экспериментальным стендом.

## Маршруты

Здесь `{sid}` — UUID попытки. Каждый маршрут с `{sid}` возвращает 404 при неизвестной сессии.

| Метод и путь | Запрос | Успех |
| --- | --- | --- |
| GET `/datasets` | — | 200 `{ datasets: Dataset[] }` |
| GET `/placement/{dataset_id}` | — | 200 `{ questions: PlacementQuestion[] }` |
| POST `/placement/{dataset_id}` | `SubmitPlacement` | 201 `SessionView` |
| POST `/sessions` | `CreateSession` | 201 `SessionView` |
| GET `/sessions/{sid}` | — | 200 `SessionView` |
| POST `/sessions/{sid}/reset` | `ResetSession` | 201 `SessionView` новой попытки |
| PATCH `/sessions/{sid}/inputs` | `EditInputs` | 200 `SessionView` |
| GET `/sessions/{sid}/diagnostics/tasks/{topic_id}` | — | 200 `TaskView` |
| POST `/sessions/{sid}/diagnostics/answers` | `SubmitAnswer` | 200 `AnswerResult` |
| GET `/sessions/{sid}/lesson/tasks/{topic_id}` | — | 200 `TaskView` |
| POST `/sessions/{sid}/lesson/answers` | `SubmitAnswer` | 200 `AnswerResult` |
| GET `/sessions/{sid}/recommendation` | — | 200 `{ session_id: Id, revision: number, recommendation: Recommendation }` |
| GET `/sessions/{sid}/plans/goal` | — | 200 `{ session_id: Id, revision: number, plan: GoalPlan \| null }` |
| GET `/sessions/{sid}/plans/optimize` | — | 200 `{ session_id: Id, revision: number, plan: OptimizePlan \| null }` |
| GET `/sessions/{sid}/history` | `?after_seq=0&limit=50` | 200 `HistoryPage` |
| GET `/experiments` | — | 200 `ExperimentView` |

## Сессии и редактирование

```ts
type Profile = "preset" | "blank"
type CreateSession = {
  request_id: Id; dataset_id: DatasetId; profile: Profile; budget_minutes: number
}
type ResetSession = Mutation & { profile: Profile; budget_minutes: number }
type TopicEdit = {
  topic_id: TopicId; title?: string; duration_minutes?: number; prerequisite_ids?: TopicId[]
}
type EditInputs = Mutation & {
  budget_minutes?: number; topic_edits?: TopicEdit[]; score_updates?: ScoreMap
  goal_topic_id?: TopicId | null; weighted_goals?: Goal[]
}
```

- Создание и сброс начинают с ревизии 1, потраченного времени 0, цели `null` и весов пресета. `preset` загружает баллы набора. `blank` выставляет все баллы в `null`. Сброс создаёт новый ID для того же исходного набора. Изменения и история прежней попытки остаются доступны по её ID.
- `PATCH` меняет только присланные поля. `topic_edits` обновляет поля существующих тем, `score_updates` — указанные оценки текущей попытки. ID и состав тем фиксированы выбранным пресетом. Название темы после обрезки пробелов содержит 1–120 символов. Нельзя задавать повторные правки темы, повторные предпосылки, ссылку на себя или цикл. Пустой `prerequisite_ids` очищает зависимости.
- `budget_minutes` задаёт общий бюджет, он должен быть не меньше уже потраченного времени. Остаток равен общему бюджету минус потраченное время. Смена длительности влияет на будущие действия, а история сохраняет фактически списанное время.
- Передача `goal_topic_id: null` убирает режим одной цели. `weighted_goals` заменяет весь список, включая очистку пустым массивом. Допустима одна запись на тему. Запрос должен содержать хотя бы одно редактируемое поле и хотя бы одно фактическое изменение.
- Сервер применяет правку целиком, проверяет итоговый граф и пересчитывает сводку по итоговому состоянию. При отказе изменений профиля, бюджета, истории и ревизии нет. При успехе ревизия увеличивается на 1 и появляется событие истории.
- Все записи требуют UUID `request_id`. Клиент создаёт его перед отправкой и при потере ответа повторяет то же тело. При точном повторе сервер возвращает сохранённые статус и тело, проверяя повтор до сравнения ревизии. Другие данные с тем же ключом дают 409. Область ключа — создание сессий либо все записывающие операции конкретной сессии вместе. Смена ревизии между чтением и записью даёт 409 `revision_conflict`.

Пример редактирования весов и бюджета в расширенной попытке с ревизией 1.

```json
{
  "request_id": "5fdd8abc-f010-4761-8074-42813a8d1a0b",
  "expected_revision": 1,
  "budget_minutes": 40,
  "goal_topic_id": "C",
  "weighted_goals": [
    { "topic_id": "C", "weight": 6 },
    { "topic_id": "E", "weight": 9 }
  ]
}
```

## Входной тест

`GET /placement/{dataset_id}` возвращает `{ questions: PlacementQuestion[] }`. Базовый набор содержит 20 вопросов, расширенный — 25. Порядок задаётся банком в `data/placement-questions.json`. У вопроса есть `question_id`, `topic_id`, `prompt` и массив `options`. Ключ и пояснение выдаются после проверки только для ошибок.

`POST /placement/{dataset_id}` принимает `request_id`, `budget_minutes` и `answers` — объект, где ключом является `question_id`, а значением индекс выбранного варианта от нуля. Требуется полный набор вопросов. Пропущенные и лишние вопросы и индексы вне диапазона дают 422 с полями в `/answers/{question_id}`. Новая попытка, событие истории и квитанция повтора сохраняются одной транзакцией. Незавершённый тест не создаёт сессию. Повтор с тем же `request_id`, набором и телом возвращает исходный результат со статусом 201. Другая операция, набор или тело с тем же ключом дают 409.

В созданной сессии `scores` содержат проценты по темам, `spent_minutes = 0`. Общий и тематические проценты считаются целочисленным округлением вниз. История начинается с `session_started` и `profile: "placement"`. У сессии есть дополнительное поле `placement`:

```ts
type PlacementQuestion = {
  question_id: string; topic_id: TopicId; prompt: string; options: string[]
}
type PlacementReport = {
  correct: number; total: number; score: number
  topics: { topic_id: TopicId; title: string; correct: number; total: number; score: number }[]
  mistakes: (PlacementQuestion & {
    selected_option: number; correct_option: number; explanation: string
  })[]
  steps: (Step & { instructions: string })[]
  total_minutes: number; shortfall_minutes: number
}
```

`steps` — темы ниже порога в топологическом порядке. Каждая тема входит один раз. Полезное время прогнозируется при верных повторных ответах. Дефицит считается относительно бюджета на момент теста. Отчёт остаётся историческим снимком при последующих занятиях и правках. Текущий расчёт следует брать из `scores`, `recommendation` и планов той же сессии. Сессии, созданные через обычный старт или сброс, возвращаются без поля `placement`.

## Диагностика и проверка после занятия

```ts
type TaskView = {
  session_id: Id; revision: number; task_id: string; topic_id: TopicId
  kind: "diagnostic" | "lesson_check"; instructions: string | null; prompt: string
  answer_kind: "text"; cost_minutes: number
}
type SubmitAnswer = Mutation & { task_id: string; answer: string }
type AnswerResult = {
  task_id: string; topic_id: TopicId; kind: "diagnostic" | "lesson_check"
  correct: boolean; explanation: string; previous_score: Score; score: 0 | 100
  minutes_charged: number; event_seq: number; session: SessionView
}
```

- В `TaskView` нет ответа или пояснения. `instructions` содержит краткий учебный материал для занятия или `null`. Запрос задания не меняет состояние. Идентификатор задачи стабилен для пары «тема и тип задачи». `expected_revision` берётся из отображаемого задания. `answer` после обрезки пробелов содержит 1–2 000 символов.
- Диагностика доступна теме с неизвестным баллом независимо от предпосылок и бюджета. `cost_minutes` и списание равны 0. У темы с известным баллом этот маршрут возвращает `task_unavailable`.
- Занятие доступно для любой темы из `eligible_topic_ids`. Сервер повторно проверяет доступность на записи ответа. Любой принятый ответ, включая неверный, списывает полную длительность. Каждый принятый диагностический ответ или ответ после занятия выставляет теме 100 или 0, сохраняет событие и возвращает пересчитанную сессию. Пустой ответ — ошибка поля, незнакомый `task_id` — 404.
- `previous_score` хранит прежнее значение, `explanation` объясняет правильное решение. Списанные минуты и новые планы берутся из `AnswerResult`. Повтор одного сетевого запроса с тем же ключом не списывает время повторно.

## Рекомендация

Для каждой темы `missing_prerequisite_ids` содержит прямые предпосылки с баллом ниже порога или неизвестным баллом. `extra_minutes` равен превышению остатка длительностью темы, минимум 0. Для освоенной темы `blockers` содержит только `mastered`. Для остальных включаются все применимые причины из перечисления, в указанном в типе порядке.

`eligible_topic_ids` содержит только диагностированные, неосвоенные, открытые и помещающиеся темы. Первый элемент — `topic_id`. `diagnostic_topic_ids` содержит все темы с неизвестным баллом. Если занятия нет, применяй первый подходящий статус в порядке `all_mastered`, `diagnostic_needed` (есть неизвестная тема), `insufficient_budget` (есть открытая диагностированная тема дороже остатка), `prerequisites_unmet`. Интерфейс показывает причины по темам при любом статусе.

## План до цели и оптимизация

- Оба маршрута читают сохранённые входы и текущую ревизию. Если цель или список весов не заданы, соответствующий `plan` равен `null`. В прогнозе последующие ответы верны. Неосвоенные темы с `null` входят в маршрут с `diagnostic_required: true`. Реальное занятие станет доступно по правилам рекомендации.
- Для плана одной цели собери множество её недостающих занятий. При обходе пропускай освоенную тему вместе с её ветвью предпосылок. Для каждого шага выбирай минимальный доступный ID. Если цель известна как освоенная, шаги пусты, длительность и дефицит 0. Иначе `shortfall_minutes` равен `max(0, total_minutes - budget.remaining_minutes)`.
- Для оптимизации план не превышает остаток, включает предпосылки и засчитывает все заявленные цели, достигнутые в результате, включая освоенные на входе. Максимизируй вес, после этого минимизируй минуты. При равенстве обоих значений выбери лексикографически меньшую последовательность шагов. Для фиксированного множества шаги упорядочиваются методом из предыдущего пункта. Общая предпосылка входит в `steps` один раз. В `shared_prerequisites` включи оплаченные темы, выступающие недостающей предпосылкой двух или более выбранных целей, с ID этих целей и стоимостью одного занятия.
- `ExcludedGoal.required_minutes` — стоимость отдельного достижения от текущего состояния. `shortfall_minutes` — дефицит относительно текущего остатка. `over_budget` означает положительный дефицит. `not_in_optimal_set` означает, что цель могла бы поместиться отдельно.
- Статус `all_goals_reached` ставится, если достигнуты все цели. При хотя бы одной достигнутой и одной исключённой статус `partial`, при нуле достигнутых — `none_achievable`. `next_reachable_goal` заполняется, когда есть ещё не освоенные цели, но ни одна из них не помещается в текущий остаток. Возьми цель с минимальной положительной недостачей, при равенстве — с меньшим ID, с полным маршрутом к ней. Из остатка при оптимизации списываются только прогнозные минуты выбранного плана. Фактический бюджет меняют принятые ответы на занятия и правка входов.

Пример `OptimizePlan` для расширенного профиля при 40 минутах.

```json
{
  "status": "partial",
  "selected_goals": ["E"],
  "excluded_goals": [
    { "topic_id": "C", "reason": "not_in_optimal_set", "required_minutes": 35, "shortfall_minutes": 0 }
  ],
  "steps": [
    { "topic_id": "B", "duration_minutes": 15, "diagnostic_required": false },
    { "topic_id": "D", "duration_minutes": 10, "diagnostic_required": false },
    { "topic_id": "E", "duration_minutes": 15, "diagnostic_required": false }
  ],
  "total_minutes": 40,
  "total_weight": 9,
  "remaining_minutes": 0,
  "shared_prerequisites": [],
  "next_reachable_goal": null
}
```

После неверного ответа на B оптимизация возвращает `none_achievable`, пустые шаги, 25 оставшихся минут и `next_reachable_goal` с C, полным маршрутом B → C за 35 минут и `additional_minutes: 10`.

## История

```ts
type EventMeta = { seq: number; revision: number; occurred_at: Timestamp }
type HistoryEvent = EventMeta & (
  | { type: "session_started"; dataset_id: DatasetId; profile: Profile | "placement"
      reset_from_session_id: Id | null; budget: Budget }
  | { type: "inputs_updated"; changes: InputChange[]; budget: Budget }
  | { type: "diagnostic_answered" | "lesson_answered"; task_id: string; topic_id: TopicId
      correct: boolean; previous_score: Score; score: 0 | 100; explanation: string
      minutes_charged: number; budget: Budget }
)
type InputChange =
  | { field: "budget_minutes"; before: number; after: number }
  | { field: "goal_topic_id"; before: TopicId | null; after: TopicId | null }
  | { field: "weighted_goals"; before: Goal[]; after: Goal[] }
  | { field: "score"; topic_id: TopicId; before: Score; after: Score }
  | { field: "topic"; topic_id: TopicId; before: Topic; after: Topic }
type HistoryPage = {
  session_id: Id; revision: number; events: HistoryEvent[]; next_after_seq: number | null
}
```

`seq` начинается с 1, порядок выдачи по возрастанию. Стартовое событие создаётся вместе с попыткой. При сбросе `reset_from_session_id` указан у новой попытки. `after_seq` — исключающая нижняя граница, по умолчанию 0. `limit` от 1 до 200, по умолчанию 50. `next_after_seq` равен последнему возвращённому `seq`, если в момент чтения есть ещё записи. В остальных случаях он равен `null`.

## Результаты экспериментов

```ts
type Mode = "A" | "B" | "C"
type Scenario = "original" | "budget_minus_5" | "first_c_lesson_failed"
type ExperimentPlan = {
  step_topic_ids: TopicId[]; achieved_goal_ids: TopicId[]
  total_weight: number; total_minutes: number
}
type ExperimentRun = {
  profile_id: string; scenario: Scenario; mode: Mode; budget_minutes: number
  failed_topic_id: TopicId | null; failure_cost_minutes: number
  expected: ExperimentPlan; actual: ExperimentPlan
  metrics: {
    valid: boolean; weight_gap: number; minutes_gap_at_equal_weight: number | null
    matches_oracle: boolean; runtime_ms: number
  }
}
type ExperimentSummary = {
  mode: Mode; run_count: number; valid_count: number; matched_oracle_count: number
}
type ControlComparison = {
  id: string; title: string; input_summary: string
  expected_summary: string; actual_summary: string; passed: boolean
  expected_completed_lessons: number | null; actual_completed_lessons: number | null
}
type ExperimentView =
  | { status: "pending"; report: null }
  | { status: "ready"; report: {
      generated_at: Timestamp; input_revision: string; profiles: string[]; runs: ExperimentRun[]
      summaries: ExperimentSummary[]; controls: ControlComparison[]
      findings: { profile_id: string; scenario: Scenario; explanation: string }[]
    } }
```

`pending` означает, что опубликованный в репозитории отчёт ещё не сформирован. API читает итоговый JSON, сформированный стендом. «Обновить отчёт» повторяет запрос чтения. Для нового сравнения изменяют профиль стенда и запускают `python -m experiments.run`. Для `ready` обязательны 36 строк с уникальными сочетаниями профиля, сценария и режима, три сводки по 12 строк, отдельные контрольные сравнения и хотя бы одно объяснение расхождения. `input_revision` — SHA-256 содержимого `data/experiment-profiles.json` в hex с окончаниями строк LF, как в Git. Сценарии идут в порядке типа `Scenario`, режимы A/B/C. `weight_gap` — эталонный вес минус полученный. `minutes_gap_at_equal_weight` — разность «полученные − эталонные минуты» при равном весе и допустимом плане, иначе `null`. Совпадение с эталоном требует допустимости и равенства веса и времени, в том числе при другом равноценном порядке. `runtime_ms` — неотрицательное число, допускает дробную часть. Его измеряют вокруг вызова режима. В сценарии ошибки минуты уже потраченного занятия указываются отдельно в `failure_cost_minutes`. В остальных сценариях `failed_topic_id: null` и `failure_cost_minutes: 0`.

## Ошибки

```ts
type ErrorResponse = {
  error: {
    code: string; message: string
    fields: { path: string; code: string; message: string }[]
    current_revision: number | null
  }
}
```

`path` — JSON Pointer относительно тела запроса, например `/topic_edits/0/prerequisite_ids`. Для пути или query используется префикс `/path` или `/query`. `message` — сообщение для человека. При конфликте сессии `current_revision` сообщает актуальную ревизию, в остальных случаях поле может быть `null`. `fields` пуст, если ошибка относится к операции целиком.

| HTTP | `error.code` | Когда |
| --- | --- | --- |
| 400 | `invalid_json` | Тело не разбирается как JSON. |
| 404 | `session_not_found`, `topic_not_found`, `task_not_found` | Не найден ресурс по URL или задача по идентификатору ответа. Неизвестная ссылка внутри редактируемых входов относится к 422. |
| 409 | `revision_conflict` | Клиент отправил устаревший номер ревизии. |
| 409 | `request_id_conflict` | Ключ уже связан с другими данными или другой операцией. |
| 409 | `task_unavailable` | Тема уже диагностирована или занятие недоступно в текущем состоянии. |
| 422 | `validation_error` | Нарушено ограничение поля, графа, бюджета или тела. Указываются пути полей, например с кодами `out_of_range`, `unknown_topic`, `duplicate`, `cycle`, `below_spent`, `no_change`. |
| 500 | `calculation_error`, `internal_error` | Расчёт не завершился достоверно или произошёл внутренний сбой. |

```json
{
  "error": {
    "code": "validation_error",
    "message": "Проверьте введённые данные",
    "fields": [
      {
        "path": "/weighted_goals/0/weight",
        "code": "out_of_range",
        "message": "Вес должен быть от 1 до 1 000 000"
      }
    ],
    "current_revision": null
  }
}
```

Недостижимая цель, отсутствие рекомендации и ещё не проведённый эксперимент возвращаются нормальными ответами со статусом внутри JSON. Клиент сохраняет последний успешный снимок при HTTP-ошибке. Экран мока использует те же формы запросов, успешных ответов и ошибок.
