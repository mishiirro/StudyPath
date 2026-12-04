import {useRef} from "react";
import {apiMode} from "./api";
import type {GoalDraft, InputDraft} from "./inputDraft";
import type {SessionView, Topic} from "./types";
import {Field, Icon, useInvalidFocus} from "./ui";

type Props = {
  view: SessionView;
  draft: InputDraft;
  change: (draft: InputDraft, path: string) => void;
  removeGoal: (index: number) => void;
  issue: (path: string) => string;
  validation: number;
  save: (simulateConflict?: boolean) => void;
  reset: () => void;
  restore: () => void;
  canReset: boolean;
  canRestore: boolean;
  busy: boolean;
  saving: boolean;
  status: string;
  saved: boolean;
};

function Prerequisites({topic, candidates, selected, error, change}: {
  topic: Topic;
  candidates: Topic[];
  selected: string[];
  error: string;
  change: (ids: string[]) => void;
}) {
  const errorId = error ? "prerequisites-" + topic.id + "-error" : undefined;
  return <fieldset className="field topic-prerequisites" tabIndex={error ? -1 : undefined}
    aria-invalid={error ? true : undefined} aria-describedby={errorId}>
    <legend>Предпосылки</legend>
    <div className="prerequisite-options">
      {candidates.map(({id, title}) => <label className="prerequisite-option" key={id} title={title}>
        <input type="checkbox" checked={selected.includes(id)} aria-label={id + " · " + title}
          onChange={(event) => change(event.target.checked ? [...selected, id].sort() : selected.filter((item) => item !== id))}/>
        <span>{id}</span>
      </label>)}
    </div>
    {error && <p id={errorId} className="field-error">{error}</p>}
  </fieldset>;
}

export function Inputs({view, draft, change, removeGoal, issue, validation, save, reset, restore,
  canReset, canRestore, busy, saving, status, saved}: Props) {
  const form = useRef<HTMLFormElement>(null);
  useInvalidFocus(form, validation, busy);

  const setGoal = (index: number, key: keyof GoalDraft, value: string) => {
    const goals = draft.goals.map((goal, i) => i === index ? {...goal, [key]: value} : goal);
    change({...draft, goals}, `/weighted_goals/${index}/${key}`);
  };
  const nextGoal = view.topics.find((topic) => !draft.goals.some((goal) => goal.topic_id === topic.id));
  const options = view.topics.map((topic) => <option key={topic.id} value={topic.id}>
    {topic.id} · {topic.title}
  </option>);

  return <form ref={form} className="input-form" noValidate onSubmit={(event) => {event.preventDefault(); save();}}>
    <fieldset className="form-fields" disabled={busy}>
      <section className="sheet input-sheet" aria-label="Время и цели">
        <div className="budget-row">
          <div>
            <h2>Время на подготовку</h2>
            <p>Задайте общий лимит на всю попытку. Уже потрачено <strong>{view.budget.spent_minutes} мин</strong>.</p>
          </div>
          <Field id="input-budget" label="Бюджет, мин" error={issue("/budget_minutes")}>
            {(props) => <input {...props} inputMode="numeric" value={draft.budget}
              onChange={(event) => change({...draft, budget: event.target.value}, "/budget_minutes")}/>}
          </Field>
        </div>

        <div className="plan-fields">
          <section className="plan-field" aria-labelledby="input-one">
            <h2 id="input-one">Одна цель</h2>
            <p>Покажет нужные занятия и время до выбранной темы.</p>
            <Field id="single-goal" label="Целевая тема" error={issue("/goal_topic_id")}>
              {(props) => <select {...props} value={draft.goal}
                onChange={(event) => change({...draft, goal: event.target.value}, "/goal_topic_id")}>
                <option value="">Выберите тему</option>{options}
              </select>}
            </Field>
          </section>

          <section className="plan-field" aria-labelledby="input-many">
            <h2 id="input-many">Несколько целей</h2>
            <p>Подберёт цели на оставшееся время. Чем больше вес, тем важнее цель.</p>
            {draft.goals.map((goal, index) => {
              const path = `/weighted_goals/${index}`;
              return <div className="goal-row" key={index}>
                <Field id={`target-${index}`} label="Тема" error={issue(path + "/topic_id")}>
                  {(props) => <select {...props} value={goal.topic_id}
                    onChange={(event) => setGoal(index, "topic_id", event.target.value)}>{options}</select>}
                </Field>
                <Field id={`weight-${index}`} label="Вес" error={issue(path + "/weight")}>
                  {(props) => <input {...props} inputMode="numeric" value={goal.weight}
                    onChange={(event) => setGoal(index, "weight", event.target.value)}/>}
                </Field>
                <button type="button" className="button icon-button remove-goal"
                  aria-label={`Удалить цель ${goal.topic_id}`} onClick={() => removeGoal(index)}><Icon name="close"/></button>
              </div>;
            })}
            <button type="button" className="button text-button add-goal" disabled={!nextGoal} onClick={() => {
              if (nextGoal) change({...draft, goals: [...draft.goals, {topic_id: nextGoal.id, weight: "1"}]}, "");
            }}><Icon name="plus"/> Добавить цель</button>
          </section>
        </div>
      </section>

      <div className="input-recovery" aria-label="Действия с параметрами">
        <p>Сброс возвращает последние сохранённые значения. Восстановление загружает учебный пример в черновик.</p>
        <div className="inline-actions">
          <button type="button" className="button outline" disabled={!canReset} onClick={reset}>Сбросить параметры</button>
          <button type="button" className="button outline" disabled={!canRestore} onClick={restore}>Восстановить исходные данные</button>
          {apiMode === "mock" && <button type="button" className="button text-button"
            onClick={() => save(true)}>Демо: конфликт данных</button>}
        </div>
      </div>

      <details className="sheet topic-editor" open>
        <summary><span>Темы и оценки</span><Icon name="down"/></summary>
        <p className="topic-help">Оценки от 0 до 100. Пустое поле означает, что тема ещё не проверена. Тема освоена от {view.mastery_threshold}%.
          Отметьте темы, которые нужно освоить перед каждым занятием.</p>
        {view.topics.map((topic) => {
          const {id, title} = topic;
          const values = draft.topics[id];
          const path = `/topics/${id}`;
          const changeTopic = (key: "title" | "duration", value: string, fieldPath: string) =>
            change({...draft, topics: {...draft.topics, [id]: {...values, [key]: value}}}, fieldPath);
          return <div className="topic-editor-row" key={id} role="group" aria-label={`Тема ${id} · ${title}`}>
            <span className="topic-letter" aria-hidden="true">{id}</span>
            <Field id={`title-${id}`} label="Название" className="topic-title" error={issue(path + "/title")}>
              {(props) => <input {...props} value={values.title}
                onChange={(event) => changeTopic("title", event.target.value, path + "/title")}/>}
            </Field>
            <Field id={`score-${id}`} label="Оценка, %" error={issue(`/score_updates/${id}`)}>
              {(props) => <input {...props} inputMode="numeric" placeholder="Нет оценки" value={draft.scores[id]}
                onChange={(event) => change({...draft, scores: {...draft.scores, [id]: event.target.value}}, `/score_updates/${id}`)}/>}
            </Field>
            <Field id={`duration-${id}`} label="Занятие, мин" error={issue(path + "/duration_minutes")}>
              {(props) => <input {...props} inputMode="numeric" value={values.duration}
                onChange={(event) => changeTopic("duration", event.target.value, path + "/duration_minutes")}/>}
            </Field>
            <Prerequisites topic={topic} candidates={view.topics.filter((candidate) => candidate.id !== id)}
              selected={values.prerequisites} error={issue(path + "/prerequisite_ids")}
              change={(prerequisites) => change({...draft, topics: {...draft.topics, [id]: {...values, prerequisites}}},
                path + "/prerequisite_ids")}/>
          </div>;
        })}
      </details>
    </fieldset>

    <div className="save-dock">
      <div className="save-status">
        <p className={saved ? "saved-text" : ""} role="status">{saved && <Icon name="check"/>}{status}</p>
      </div>
      <div className="save-actions">
        <button type="submit" className="button primary" disabled={busy}>{saving ? "Пересчитываем…" : "Пересчитать маршрут"}</button>
      </div>
    </div>
  </form>;
}
