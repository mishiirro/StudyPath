import {useRef, type Ref} from "react";
import type {Dataset, DatasetId, StartMode} from "./types";
import {Alert, Field, Icon, useInvalidFocus} from "./ui";
import studyJourney from "./assets/study-journey.svg";

type Props = {
  headingRef: Ref<HTMLHeadingElement>;
  resumePlacement: boolean;
  datasets: Dataset[];
  datasetId: DatasetId;
  setDatasetId: (id: DatasetId) => void;
  profile: StartMode;
  setProfile: (profile: StartMode) => void;
  budget: string;
  setBudget: (value: string) => void;
  busy: boolean;
  paused: boolean;
  error: string;
  budgetError: string;
  validation: number;
  create: () => void;
  retry?: () => void;
  back?: () => void;
};

const fallbackSets = [
  {id: "base-a-d", title: "Базовый набор A–D"},
  {id: "extended-a-e", title: "Расширенный набор A–E"},
];

export function Start({headingRef, resumePlacement, datasets, datasetId, setDatasetId, profile, setProfile, budget, setBudget, busy, paused,
  error, budgetError, validation, create, retry, back}: Props) {
  const form = useRef<HTMLFormElement>(null);
  useInvalidFocus(form, validation, paused);
  const dataset = datasets.find((item) => item.id === datasetId);
  const testAction = resumePlacement ? "Продолжить входной тест" : "Начать входной тест";
  return <main className="start-page">
    <header className="page-heading start-heading">
      <div className="start-intro">
        <div className="start-intro-copy">
          <span className="start-kicker">ПЕРСОНАЛЬНЫЙ МАРШРУТ ОБУЧЕНИЯ</span>
          <h1 ref={headingRef} tabIndex={-1}>Начните подготовку</h1>
          <p>Проверьте знания и узнайте, какие темы можно освоить за отведённое время.</p>
          <div className="start-highlights" aria-label="Как работает StudyPath">
            <span><Icon name="check"/> По вашим знаниям</span>
            <span><Icon name="clock"/> В рамках вашего времени</span>
          </div>
        </div>
        <img className="start-illustration" src={studyJourney} alt="" aria-hidden="true"/>
      </div>
    </header>
    {error && <Alert message={error} retry={retry} busy={busy}/>}
    <div className="start-layout">
      <form ref={form} className="sheet start-form" noValidate onSubmit={(event) => {event.preventDefault(); create();}}>
        <Field id="dataset" label="Учебный набор">
          {(props) => <select {...props} disabled={paused} value={datasetId}
            onChange={(event) => setDatasetId(event.target.value as DatasetId)}>
            {(datasets.length ? datasets : fallbackSets).map((item) => <option value={item.id} key={item.id}>{item.title}</option>)}
          </select>}
        </Field>
        <fieldset className="profile-picker" disabled={paused}>
          <legend>Начальные оценки</legend>
          <label className="radio-option">
            <input type="radio" name="profile" checked={profile === "placement"} onChange={() => setProfile("placement")}/>
            <span><strong>Входной тест</strong><small>Ответьте на вопросы по всем темам и получите план с разбором ошибок.</small></span>
          </label>
          <label className="radio-option">
            <input type="radio" name="profile" checked={profile === "preset"} onChange={() => setProfile("preset")}/>
            <span><strong>С готовыми оценками</strong><small>Сразу перейдите к доступным занятиям.</small></span>
          </label>
          <label className="radio-option">
            <input type="radio" name="profile" checked={profile === "blank"} onChange={() => setProfile("blank")}/>
            <span><strong>С чистого листа</strong><small>Сначала пройдите диагностику тем.</small></span>
          </label>
        </fieldset>
        <Field id="start-budget" label="Бюджет, мин" error={budgetError}>
          {(props) => <input {...props} inputMode="numeric" disabled={paused} value={budget}
            onChange={(event) => setBudget(event.target.value)}/>}
        </Field>
        <div className="start-actions">
          <button type="submit" className="button primary" disabled={paused}>
            {busy ? "Подготавливаем…" : profile === "placement" ? testAction : "Начать попытку"}<Icon name="arrow"/>
          </button>
          {back && <button type="button" className="button text-button" disabled={paused} onClick={back}>Вернуться</button>}
        </div>
      </form>
      {dataset && <aside className="start-outline">
        <div className="start-outline-heading">
          <div>
            <span className="start-kicker">ВАШИ ШАГИ</span>
            <h2>Темы набора</h2>
          </div>
          <span className="start-topic-count">
            {dataset.topics.length} {dataset.topics.length === 4 ? "темы" : "тем"}
          </span>
        </div>
        <ul>
          {dataset.topics.map((topic) => <li key={topic.id}>
            <span className="topic-letter" aria-hidden="true">{topic.id}</span>
            <span>{topic.title}</span>
            <span className="duration">{topic.duration_minutes} мин</span>
          </li>)}
        </ul>
        <p>Тема считается освоенной при оценке от {dataset.mastery_threshold}%.</p>
      </aside>}
    </div>
  </main>;
}
