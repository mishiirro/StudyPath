import {useEffect, useState} from "react";
import {api} from "./api";
import type {ExperimentMode, ExperimentPlan, ExperimentScenario, ExperimentView} from "./types";

const scenarioNames: Record<ExperimentScenario, string> = {
  original: "Исходный бюджет",
  budget_minus_5: "Бюджет −5 минут",
  first_c_lesson_failed: "Ошибка на первом шаге C",
};

function PlanCell({plan}: {plan: ExperimentPlan}) {
  return <td>
    {plan.step_topic_ids.join(" → ") || "Без занятий"}
    <span>Цели {plan.achieved_goal_ids.join(", ") || "—"} · вес {plan.total_weight} · {plan.total_minutes} мин</span>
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
    <section className="hero">
      <div>
        <p className="eyebrow">ВОСПРОИЗВОДИМЫЙ ОТЧЁТ</p>
        <h2>Сравнение способов планирования</h2>
      </div>
      <button className="button outline" disabled={loading} onClick={refresh}>Обновить отчёт</button>
    </section>
    {loading && <p className="note" role="status">Загружаем отчёт…</p>}
    {error && !loading && <p className="alert" role="alert">{error}{data?.status === "ready" && " · Показан последний полученный отчёт."}</p>}
    {data?.status === "pending" && !error && !loading && <section className="panel">
      <h3>Отчёт ещё не опубликован</h3>
      <p>После запуска стенда здесь будут 36 прогонов и контрольные сравнения.</p>
    </section>}
    {data?.status === "ready" && <>
      <div className="summary-cards" role="group" aria-label="Режим планирования">
        {data.report.summaries.map((summary) => <button
          key={summary.mode}
          type="button"
          className={"summary-card " + (mode === summary.mode ? "selected" : "")}
          aria-pressed={mode === summary.mode}
          onClick={() => setMode(summary.mode)}
        >
          <b>Режим {summary.mode}</b>
          <strong>{summary.matched_oracle_count} <small>/ {summary.run_count}</small></strong>
          <span>совпадений с эталоном</span>
          <small>{summary.valid_count} допустимых планов</small>
        </button>)}
      </div>
      <section className="panel">
        <div className="section-title">
          <div><p className="eyebrow">ФАКТИЧЕСКИЕ МЕТРИКИ API</p><h2 id="experiment-mode">Режим {mode}</h2></div>
          <small>{new Date(data.report.generated_at).toLocaleString("ru-RU")}</small>
        </div>
        <p className="experiment-meta">Профили ({data.report.profiles.length}) — {data.report.profiles.join(", ")}</p>
        <p className="experiment-meta">Ревизия входов — <code>{data.report.input_revision}</code></p>
        <div className="table-scroll" tabIndex={0} role="region" aria-labelledby="experiment-mode">
          <table>
            <caption className="experiment-meta">Вес и учебные минуты по каждому сценарию</caption>
            <thead><tr>
              <th scope="col">Профиль и сценарий</th><th scope="col">Эталон</th><th scope="col">Получено</th>
              <th scope="col">Разница</th><th scope="col">Расчёт, мс</th><th scope="col">Итог</th>
            </tr></thead>
            <tbody>{data.report.runs.filter((run) => run.mode === mode).map((run) => <tr key={run.profile_id + run.scenario}>
              <th scope="row">{run.profile_id}
                <span>{scenarioNames[run.scenario]} · {run.budget_minutes} мин</span>
                {run.failed_topic_id && <span>Ошибка на {run.failed_topic_id} · списано {run.failure_cost_minutes} мин</span>}
              </th>
              <PlanCell plan={run.expected}/>
              <PlanCell plan={run.actual}/>
              <td>Вес {run.metrics.weight_gap}
                {run.metrics.minutes_gap_at_equal_weight !== null && <span>Время {run.metrics.minutes_gap_at_equal_weight} мин</span>}
              </td>
              <td>{run.metrics.runtime_ms.toFixed(2)}</td>
              <td className={run.metrics.matches_oracle ? "pass" : "fail"}>
                {run.metrics.matches_oracle ? "Совпало" : "Расхождение"}
                <span>{run.metrics.valid ? "Допустимый план" : "Недопустимый план"}</span>
              </td>
            </tr>)}</tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <p className="eyebrow">КОНТРОЛЬНЫЕ СРАВНЕНИЯ</p>
        <h2>Сценарии методички</h2>
        {data.report.controls.map((control) => <div className="control" key={control.id}>
          <b className={control.passed ? "pass" : "fail"}>{control.passed ? "Пройдено" : "Расхождение"} · {control.title}</b>
          <span>{control.input_summary}</span>
          <span>Ожидалось — {control.expected_summary}</span>
          <span>Получено — {control.actual_summary}</span>
        </div>)}
      </section>
      {data.report.findings.map((finding, index) => <p className="callout warning" key={index}>
        {finding.profile_id} · {scenarioNames[finding.scenario]} — {finding.explanation}
      </p>)}
    </>}
  </div>;
}
