import {useEffect, useRef, useState, type CSSProperties} from "react";
import {apiMode} from "./api";
import {Field, Icon, topicName} from "./ui";
import type {HistoryEvent, Score, SessionView, TaskKind, TaskView, Topic, TopicId} from "./types";

export type AnswerFeedback = {
  correct: boolean;
  score: number;
  explanation: string;
  minutes: number;
  topicId: TopicId;
  kind: TaskKind;
};

type Props = {
  view: SessionView;
  events: HistoryEvent[];
  task: TaskView | null;
  answer: string;
  setAnswer: (value: string) => void;
  result: AnswerFeedback | null;
  busy: boolean;
  openTask: (kind: TaskKind, id: TopicId) => void;
  send: () => void;
  clearResult: () => void;
};

const recommendationMessages = {
  all_mastered: ["Все темы освоены", "Откройте планы целей, чтобы посмотреть результат."],
  diagnostic_needed: ["Начните с диагностики", "Проверьте знания, чтобы StudyPath предложил занятие."],
  insufficient_budget: ["Не хватает времени", "Увеличьте бюджет или посмотрите, сколько времени нужно каждой теме."],
  prerequisites_unmet: ["Сначала изучите предпосылки", "На карте видно, какие темы нужны для доступа к занятиям."],
} as const;

const demoAnswers: Record<string, string> = {A: "x = 4", B: "x > 0", C: "3", D: "4", E: "2"};

function scoreText(score: Score) {
  return score === null ? "Нет оценки" : `${score}%`;
}

function mapPositions(topics: Topic[]) {
  const byId = new Map(topics.map((topic) => [topic.id, topic]));
  const levels = new Map<TopicId, number>();
  function level(id: TopicId, seen = new Set<TopicId>()): number {
    const known = levels.get(id);
    if (known !== undefined) return known;
    if (seen.has(id)) return 0;
    seen.add(id);
    const prerequisites = byId.get(id)?.prerequisite_ids ?? [];
    const result = Math.max(0, ...prerequisites.map((prerequisite) => level(prerequisite, seen) + 1));
    seen.delete(id);
    levels.set(id, result);
    return result;
  }
  const rowsByColumn = new Map<number, number>();
  const positions = new Map<TopicId, {x: number; y: number}>();
  for (const topic of topics) {
    const column = level(topic.id);
    const row = rowsByColumn.get(column) ?? 0;
    positions.set(topic.id, {x: column * 220 + 10, y: row * 144 + 8});
    rowsByColumn.set(column, row + 1);
  }
  return {
    positions,
    width: (Math.max(0, ...levels.values()) + 1) * 220,
    height: Math.max(1, ...rowsByColumn.values()) * 144,
  };
}

function TopicMap({view, busy, openTask}: Pick<Props, "view" | "busy" | "openTask">) {
  const {positions, width, height} = mapPositions(view.topics);
  const recommendation = view.recommendation;
  const statuses = new Map(recommendation.topic_statuses.map((status) => [status.topic_id, status]));
  return <section className="sheet content-sheet">
    <h2>Карта тем</h2>
    <p className="section-copy">Зависимости показывают, что нужно освоить раньше. Выберите доступную тему, чтобы открыть задание.</p>
    <div className="topic-map" style={{"--map-height": `${height}px`} as CSSProperties}>
      <svg className="map-edges" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true">
        <defs><marker id="map-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto">
          <path d="M0 0 L0 6 L7 3 Z"/>
        </marker></defs>
        {view.topics.flatMap((topic) => topic.prerequisite_ids.map((id) => {
          const start = positions.get(id);
          const end = positions.get(topic.id);
          if (!start || !end) return null;
          return <path key={id + "-" + topic.id}
            d={`M${start.x + 184} ${start.y + 61} C${start.x + 214} ${start.y + 61} ${end.x - 22} ${end.y + 61} ${end.x - 4} ${end.y + 61}`}
            markerEnd="url(#map-arrow)"/>;
        }))}
      </svg>
      {view.topics.map((topic) => {
        const {id, title, duration_minutes: duration, prerequisite_ids: prerequisites} = topic;
        const status = statuses.get(id);
        const diagnostic = recommendation.diagnostic_topic_ids.includes(id);
        const available = recommendation.eligible_topic_ids.includes(id);
        const position = positions.get(id)!;
        const condition = status?.mastered ? "mastered" : available ? "available" : diagnostic ? "diagnostic" : "blocked";
        const blockers = [
          status?.missing_prerequisite_ids.length ? `Сначала ${status.missing_prerequisite_ids.join(", ")}` : "",
          status?.extra_minutes ? `Нужно ещё ${status.extra_minutes} мин` : "",
        ].filter(Boolean);
        const label = status?.mastered ? "Освоена" : available ? "Доступно занятие" :
          diagnostic ? ["Нужна диагностика", ...blockers].join(" · ") : blockers.join(" · ");
        const content = <>
          <span className="map-node-title"><span className="topic-letter">{id}</span><strong title={title}>{title}</strong></span>
          <span className="map-node-meta">{scoreText(view.scores[id])} · {duration} мин</span>
          <span className="map-node-state">{label}</span>
          {prerequisites.length > 0 && <span className="map-dependencies">Предпосылки: {prerequisites.join(", ")}</span>}
        </>;
        const style = {
          "--node-x": `${position.x / width * 100}%`, "--node-y": `${position.y}px`, "--node-width": `${184 / width * 100}%`,
        } as CSSProperties;
        return available || diagnostic ?
          <button type="button" key={id} className={`map-node ${condition}`} style={style} disabled={busy}
            onClick={() => openTask(diagnostic ? "diagnostic" : "lesson_check", id)}>{content}</button> :
          <div key={id} className={`map-node ${condition}`} style={style}>{content}</div>;
      })}
    </div>
  </section>;
}

function History({events}: {events: HistoryEvent[]}) {
  return <section className="sheet content-sheet">
    <h2>История попытки</h2>
    {events.length === 0 ? <p className="section-copy">Здесь появятся ответы и изменения данных.</p> :
      <ol className="history">
        {[...events].reverse().map((event) => {
          const heading = event.type === "session_started" ?
            (event.profile === "placement" ? "Входной тест завершён" : "Попытка создана") :
            event.type === "inputs_updated" ? "Входные данные обновлены" :
            event.type === "diagnostic_answered" ? "Диагностика" : "Занятие";
          return <li key={event.seq}>
            <div>
              <strong>{heading}</strong>
              {event.type === "diagnostic_answered" || event.type === "lesson_answered" ?
                <p>{event.topic_id} · {event.correct ? "Верно" : "Неверно"} · {scoreText(event.previous_score)} → {scoreText(event.score)} · списано {event.minutes_charged} мин · осталось {event.budget.remaining_minutes} мин</p> :
                <p>{event.type === "inputs_updated" ? `Осталось ${event.budget.remaining_minutes} мин` : `Бюджет ${event.budget.total_minutes} мин`}</p>}
            </div>
            <time dateTime={event.occurred_at}>{new Date(event.occurred_at).toLocaleString("ru-RU")}</time>
          </li>;
        })}
      </ol>}
  </section>;
}

export function Attempt({view, events, task, answer, setAnswer, result, busy, openTask, send, clearResult}: Props) {
  const [chosenLesson, setChosenLesson] = useState("");
  const answerInput = useRef<HTMLInputElement>(null);
  const resultBox = useRef<HTMLDivElement>(null);
  const recommendation = view.recommendation;
  const mastered = recommendation.topic_statuses.filter((status) => status.mastered).length;
  const eligible = recommendation.eligible_topic_ids;
  const suggested = recommendation.topic_id;
  const selected = eligible.includes(chosenLesson) ? chosenLesson : suggested ?? eligible[0];
  const message = recommendation.status === "available" ? null : recommendationMessages[recommendation.status];
  const remainingPercent = view.budget.total_minutes === 0 ? 0 :
    Math.min(100, Math.max(0, view.budget.remaining_minutes / view.budget.total_minutes * 100));

  useEffect(() => {if (task && !busy) answerInput.current?.focus();}, [task, busy]);
  useEffect(() => {if (result) resultBox.current?.focus();}, [result]);

  return <div className="stack">
    <dl className="attempt-stats">
      <div className="stat-remaining">
        <dt><span className="metric-icon metric-blue"><Icon name="clock"/></span>Осталось</dt>
        <dd>{view.budget.remaining_minutes} <span>мин</span></dd>
        <div className="budget-progress" role="progressbar" aria-label="Остаток времени"
          aria-valuemin={0} aria-valuemax={Math.max(view.budget.total_minutes, 1)} aria-valuenow={view.budget.remaining_minutes}>
          <span style={{width: `${remainingPercent}%`}}/>
        </div>
      </div>
      <div className="stat-spent">
        <dt><span className="metric-icon metric-teal"><Icon name="refresh"/></span>Потрачено</dt>
        <dd>{view.budget.spent_minutes} <span>из {view.budget.total_minutes} мин</span></dd>
      </div>
      <div className="stat-mastered">
        <dt><span className="metric-icon metric-violet"><Icon name="check"/></span>Освоено</dt>
        <dd>{mastered} <span>из {view.topics.length} тем</span></dd>
      </div>
    </dl>

    {result && <div ref={resultBox} tabIndex={-1} className={`answer-result ${result.correct ? "success" : "warning"}`} role="status">
      <Icon name={result.correct ? "check" : "info"}/>
      <div>
        <strong>{result.correct ? "Ответ верный" : "Ответ неверный"} · {topicName(view, result.topicId)} · {result.score}%</strong>
        <p>{result.explanation}</p>
        <p>{result.kind === "diagnostic" ? "Время не потрачено." : `Потрачено ${result.minutes} мин. План обновлён.`}</p>
      </div>
      <button className="button icon-button" type="button" aria-label="Закрыть результат" onClick={clearResult}><Icon name="close"/></button>
    </div>}

    {task ? <form className="sheet content-sheet task-form" onSubmit={(event) => {event.preventDefault(); if (answer.trim()) send();}}>
      <h2>{task.kind === "diagnostic" ? "Диагностика" : "Проверка после занятия"} · {topicName(view, task.topic_id)}</h2>
      {task.instructions && <p className="section-copy">{task.instructions}</p>}
      <p className="task-prompt">{task.prompt}</p>
      <Field id="task-answer" label="Ваш ответ">
        {(props) => <input {...props} ref={answerInput} disabled={busy} value={answer}
          onChange={(event) => setAnswer(event.target.value)}/>}
      </Field>
      {apiMode === "mock" && <div className="inline-actions">
        <button type="button" className="button outline" disabled={busy} onClick={() => setAnswer(demoAnswers[task.topic_id])}>Верный ответ</button>
        <button type="button" className="button outline" disabled={busy} onClick={() => setAnswer("неверный ответ")}>Неверный ответ</button>
      </div>}
      <div className="task-actions">
        <p><Icon name="clock"/>{task.kind === "diagnostic" ? "Диагностика без расхода времени" : `${task.cost_minutes} мин при любом ответе`}</p>
        <button className="button primary" type="submit" disabled={busy || !answer.trim()}>{busy ? "Проверяем…" : "Отправить ответ"}</button>
      </div>
    </form> : <section className="next-step">
      <div>
        <span className="next-step-kicker"><Icon name="route"/> ВАША РЕКОМЕНДАЦИЯ</span>
        <h2>{suggested ? "Следующее занятие" : message?.[0] ?? "Доступные занятия"}</h2>
        {suggested && <p><strong>{suggested} · {topicName(view, suggested)}</strong> — {view.topics.find((topic) => topic.id === suggested)?.duration_minutes} мин</p>}
        {!suggested && message && <p>{message[1]}</p>}
      </div>
      {eligible.length > 0 ? <div className="lesson-controls">
        <Field id="lesson-select" label="Доступное занятие">
          {(props) => <select {...props} disabled={busy} value={selected} onChange={(event) => setChosenLesson(event.target.value)}>
            {eligible.map((id) => <option key={id} value={id}>{id} · {topicName(view, id)}</option>)}
          </select>}
        </Field>
        <button className="button primary" type="button" disabled={busy} onClick={() => openTask("lesson_check", selected)}>
          Открыть занятие <Icon name="arrow"/>
        </button>
      </div> : recommendation.diagnostic_topic_ids.length > 0 && <div className="inline-actions">
        {recommendation.diagnostic_topic_ids.map((id) => <button type="button" className="button outline"
          key={id} disabled={busy} onClick={() => openTask("diagnostic", id)}>Диагностика {id}</button>)}
      </div>}
    </section>}

    <TopicMap view={view} busy={busy} openTask={openTask}/>
    <History events={events}/>
  </div>;
}
