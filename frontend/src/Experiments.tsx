import {useEffect, useState} from "react";
import {api} from "./api";
import {Alert, Icon} from "./ui";
import type {ExperimentMode, ExperimentPlan, ExperimentScenario, ExperimentView} from "./types";

const scenarioNames: Record<ExperimentScenario, string> = {
  original: "Исходный бюджет",
  budget_minus_5: "Бюджет −5 минут",
  first_c_lesson_failed: "Ошибка на первом шаге C",
};

const modeNames: Record<ExperimentMode, string> = {
  A: "По порядку тем",
  B: "По весу на минуту",
  C: "По суммарному весу",
};

const profileNames: Record<string, string> = {
  "shared-prerequisite": "Общая предпосылка",
  "independent-goals": "Независимые цели",
  "exact-budget": "Цель ровно в лимит",
  "unreachable-after-change": "Ни одна цель не помещается",
};

function PlanCell({plan, label}: {plan: ExperimentPlan; label: string}) {
  return <td role="cell">
    <span className="mobile-cell-label" aria-hidden="true">{label}</span>
    {plan.step_topic_ids.join(" → ") || "Без занятий"}
    <span className="cell-note">Цели {plan.achieved_goal_ids.join(", ") || "—"} · вес {plan.total_weight} · {plan.total_minutes} мин</span>
  </td>;
}

export function Experiments() {
  const [mode, setMode] = useState<ExperimentMode>("A");
  const [data, setData] = useState<ExperimentView | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    api.getExperiments().then((view) => {
      if (!active) return;
      setData(view);
      setError("");
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof Error ? reason.message : "Не удалось загрузить отчёт");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [revision]);

  const refresh = () => {
    setLoading(true);
    setRevision((previous) => previous + 1);
  };

  return <div className="stack">
    <div className="report-toolbar">
      {data?.status === "ready" && <p>Отчёт от <time dateTime={data.report.generated_at}>{new Date(data.report.generated_at).toLocaleDateString("ru-RU")}</time></p>}
      <button className="button outline" disabled={loading} onClick={refresh}><Icon name="refresh"/> Обновить отчёт</button>
    </div>
    {loading && <p className="section-copy" role="status">Загружаем отчёт…</p>}
    {error && !loading && <Alert message={data?.status === "ready" ? `${error} Показан последний отчёт.` : error}/>}
    {data?.status === "pending" && !error && !loading && <section className="sheet content-sheet">
      <h2>Отчёт ещё не опубликован</h2>
      <p className="section-copy">После подготовки отчёта здесь будут 36 результатов и контрольные сравнения.</p>
    </section>}
    {data?.status === "ready" && <>
      <div className="report-modes" role="group" aria-label="Способ планирования">
        {data.report.summaries.map((summary) => <button
          key={summary.mode}
          type="button"
          className="report-mode"
          aria-pressed={mode === summary.mode}
          onClick={() => setMode(summary.mode)}
        >
          <span className="report-mode-name"><span className="topic-letter">{summary.mode}</span><strong>{modeNames[summary.mode]}</strong></span>
          <span className="report-outcome"><strong>{summary.matched_oracle_count} из {summary.run_count}</strong> совпали с эталоном</span>
          <span className="report-meter" aria-hidden="true"><span style={{width: `${summary.matched_oracle_count / Math.max(summary.run_count, 1) * 100}%`}}/></span>
          <span className="report-caption">Допустимых планов: {summary.valid_count}</span>
        </button>)}
      </div>
      <section className="sheet content-sheet report-table">
        <h2 id="experiment-mode">Результаты режима {mode}</h2>
        <p className="section-copy">Маршруты, вес целей и время по каждому сценарию.</p>
        <div className="run-list">
          <table role="table" aria-labelledby="experiment-mode">
            <thead role="rowgroup"><tr role="row">
              <th role="columnheader" scope="col">Профиль и сценарий</th><th role="columnheader" scope="col">Эталон</th><th role="columnheader" scope="col">Получено</th>
              <th role="columnheader" scope="col">Разница</th><th role="columnheader" scope="col">Расчёт</th><th role="columnheader" scope="col">Итог</th>
            </tr></thead>
            <tbody role="rowgroup">{data.report.runs.filter((run) => run.mode === mode).map((run) => <tr role="row" key={run.profile_id + run.scenario}>
              <th role="rowheader" scope="row">{profileNames[run.profile_id] ?? run.profile_id}
                <span className="cell-note">{scenarioNames[run.scenario]} · {run.budget_minutes} мин</span>
                {run.failed_topic_id && <span className="cell-note">Ошибка на {run.failed_topic_id} · списано {run.failure_cost_minutes} мин</span>}
              </th>
              <PlanCell plan={run.expected} label="Эталон"/>
              <PlanCell plan={run.actual} label="Получено"/>
              <td role="cell"><span className="mobile-cell-label" aria-hidden="true">Разница</span>Вес {run.metrics.weight_gap}
                {run.metrics.minutes_gap_at_equal_weight !== null && <span className="cell-note">Время {run.metrics.minutes_gap_at_equal_weight} мин</span>}
              </td>
              <td role="cell"><span className="mobile-cell-label" aria-hidden="true">Расчёт</span>{run.metrics.runtime_ms.toFixed(2)} мс</td>
              <td role="cell" className={run.metrics.matches_oracle ? "saved-text" : "warning-text"}>
                <span className="mobile-cell-label" aria-hidden="true">Итог</span>
                {run.metrics.matches_oracle ? "Совпало" : "Расхождение"}
                <span className="cell-note">{run.metrics.valid ? "Допустимый план" : "Недопустимый план"}</span>
              </td>
            </tr>)}</tbody>
          </table>
        </div>
        <details className="report-source">
          <summary>Данные отчёта</summary>
          <p>Профилей: {data.report.profiles.length}. Отчёт сформирован {new Date(data.report.generated_at).toLocaleString("ru-RU")}.</p>
          <p>Контрольная сумма входов <code>{data.report.input_revision}</code></p>
        </details>
      </section>
      <section className="sheet content-sheet">
        <h2>Контрольные сценарии</h2>
        {data.report.controls.map((control) => <div className="control" key={control.id}>
          <strong>{control.title}</strong>
          <b className={control.passed ? "saved-text" : "warning-text"}>{control.passed ? "Пройдено" : "Расхождение"}</b>
          <span>{control.input_summary}</span>
          <span>Ожидалось — {control.expected_summary}</span>
          <span>Получено — {control.actual_summary}</span>
        </div>)}
      </section>
      {data.report.findings.map((finding, index) => <p className="report-note warning" key={index}>
        {profileNames[finding.profile_id] ?? finding.profile_id} · {scenarioNames[finding.scenario]} — {finding.explanation}
      </p>)}
    </>}
  </div>;
}
