import {useEffect, useRef} from "react";
import type {PlacementAnswers, PlacementQuestion, PlacementReport, Recommendation} from "./types";
import {Alert, Icon} from "./ui";

type TestProps = {
  questions: PlacementQuestion[];
  index: number;
  answers: PlacementAnswers;
  select: (id: string, option: number) => void;
  move: (index: number) => void;
  submit: (answers: PlacementAnswers) => void;
  cancel: () => void;
  error: string;
  retry?: () => void;
  busy: boolean;
  paused: boolean;
};

export function PlacementTest({questions, index, answers, select, move, submit, cancel, error, retry, busy, paused}: TestProps) {
  const prompt = useRef<HTMLHeadingElement>(null);
  const question = questions[index];
  const selected = answers[question.question_id];
  const last = index + 1 === questions.length;

  useEffect(() => {
    window.scrollTo(0, 0);
    prompt.current?.focus({preventScroll: true});
  }, [index]);

  return <main className="start-page placement-test">
    <header className="page-heading placement-test-heading">
      <div>
        <h1>Входной тест</h1>
        <p>Тест не расходует время на занятия.</p>
      </div>
      <button type="button" className="button text-button" disabled={paused} onClick={cancel}>К настройкам</button>
    </header>
    {error && <Alert message={error} retry={retry} busy={busy} focus/>}
    <form className="sheet placement-question" onSubmit={(event) => {
      event.preventDefault();
      if (selected === undefined || paused) return;
      if (last) submit(answers);
      else move(index + 1);
    }}>
      <div className="placement-progress">
        <span id="placement-progress-label">Вопрос {index + 1} из {questions.length}</span>
        <progress aria-labelledby="placement-progress-label" value={index + 1} max={questions.length}/>
      </div>
      <h2 id="placement-question" aria-describedby="placement-progress-label" ref={prompt} tabIndex={-1}>{question.prompt}</h2>
      <fieldset className="profile-picker" aria-labelledby="placement-question" disabled={paused}>
        {question.options.map((option, optionIndex) => <label className="radio-option" key={option}>
          <input type="radio" name="placement-option" checked={selected === optionIndex}
            onChange={() => select(question.question_id, optionIndex)}/>
          <span>{option}</span>
        </label>)}
      </fieldset>
      <div className="placement-actions">
        {index > 0 && <button type="button" className="button outline" disabled={paused}
          onClick={() => move(index - 1)}>Предыдущий вопрос</button>}
        <button type="submit" className="button primary" disabled={selected === undefined || paused}>
          {busy ? "Проверяем ответы…" : last ? "Показать результат" : "Следующий вопрос"}<Icon name="arrow"/>
        </button>
      </div>
    </form>
  </main>;
}

type ResultProps = {
  report: PlacementReport;
  threshold: number;
  status: Recommendation["status"];
  start: () => void;
  editBudget: () => void;
};

export function PlacementResult({report, threshold, status, start, editBudget}: ResultProps) {
  const {topics, steps, mistakes} = report;
  const titles = new Map(topics.map((topic) => [topic.topic_id, topic.title]));
  const needsBudget = status === "insufficient_budget";
  const action = needsBudget ? "Изменить бюджет" : status === "available" ? "Перейти к занятиям" : "К попытке";

  return <div className="stack placement-result">
    <section className="placement-summary" aria-label="Итог входного теста">
      <div>
        <p><strong>{report.correct} из {report.total}</strong> ответов верны · {report.score}%</p>
        <p>Порог освоения каждой темы — {threshold}%.</p>
      </div>
      <button type="button" className="button primary" onClick={needsBudget ? editBudget : start}>
        {action} <Icon name="arrow"/>
      </button>
    </section>

    <div className="sheet placement-breakdown">
      <section aria-labelledby="placement-topics">
        <h2 id="placement-topics">Результаты по темам</h2>
        <ul className="placement-topics">
          {topics.map((topic) => <li key={topic.topic_id}>
            <div>
              <strong>{topic.title}</strong>
              <small className={topic.score < threshold ? "warning-text" : "saved-text"}>
                {topic.score < threshold ? "Нужно повторить" : "Освоена"}
              </small>
            </div>
            <span>{topic.correct}/{topic.total} · <strong>{topic.score}%</strong></span>
          </li>)}
        </ul>
      </section>
      <section aria-labelledby="placement-route">
        <h2 id="placement-route">План по итогам теста</h2>
        {steps.length ? <>
          <p className="section-copy"><strong>{report.total_minutes} мин</strong> на все темы ниже при верных повторных ответах.</p>
          {report.shortfall_minutes > 0 && <div className="placement-shortfall">
            <p className="warning-text">Для полного плана на момент теста не хватало {report.shortfall_minutes} мин.</p>
            {!needsBudget && <button type="button" className="button text-button" onClick={editBudget}>Изменить бюджет</button>}
          </div>}
          <ol className="placement-steps">
            {steps.map((step) => <li key={step.topic_id}>
              <div><strong>{titles.get(step.topic_id)}</strong><p>{step.instructions}</p></div>
              <span className="duration">{step.duration_minutes} мин</span>
            </li>)}
          </ol>
        </> : <p className="section-copy">Все темы достигли порога освоения.</p>}
      </section>
    </div>

    <section className="sheet content-sheet placement-mistakes">
      <h2>Разбор ошибок</h2>
      {mistakes.length === 0 ? <p className="section-copy">Все ответы верны.</p> :
        mistakes.map((mistake) => <details key={mistake.question_id}>
          <summary><span>{titles.get(mistake.topic_id)}</span> {mistake.prompt}</summary>
          <div>
            <p>Ваш ответ — <strong>{mistake.options[mistake.selected_option]}</strong></p>
            <p>Верный ответ — <strong>{mistake.options[mistake.correct_option]}</strong></p>
            <p>{mistake.explanation}</p>
          </div>
        </details>)}
    </section>
  </div>;
}
