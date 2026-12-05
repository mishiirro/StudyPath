import type {SessionView, Step, TopicId} from "./types";
import {Icon, topicName} from "./ui";

function Route({steps, view, empty}: {steps: Step[]; view: SessionView; empty: string}) {
  if (!steps.length) return <p className="section-copy">{empty}</p>;
  return <ol className="route-steps" aria-label="Порядок занятий">
    {steps.map((step) => <li key={step.topic_id}>
      <span className="route-id">{step.topic_id}</span>
      <span><strong>{topicName(view, step.topic_id)}</strong>
        {step.diagnostic_required && <small>Сначала диагностика</small>}</span>
      <span className="duration">{step.duration_minutes} мин</span>
    </li>)}
  </ol>;
}

function name(view: SessionView, id: TopicId) {
  return `${id} · ${topicName(view, id)}`;
}

export function Goals({view, edit}: {view: SessionView; edit: () => void}) {
  const one = view.goal_plan;
  const many = view.optimize_plan;
  const mastered = view.inputs.weighted_goals.filter(({topic_id}) => (view.scores[topic_id] ?? 0) >= view.mastery_threshold);
  return <div className="stack">
    <div className="plan-context">
      <div><p><Icon name="clock"/><strong>Осталось {view.budget.remaining_minutes} мин</strong></p>
        <p>Прогноз предполагает верные ответы на следующих занятиях.</p></div>
      <button className="button outline" type="button" onClick={edit}>Изменить цели <Icon name="arrow"/></button>
    </div>
    <div className="sheet plan-results">
      <section className="plan-result">
        <h2>Одна цель</h2>
        <p className="section-copy">Все занятия, которые нужны для выбранной темы.</p>
        {one ? <>
          <h3 className="plan-target">{name(view, one.goal_topic_id)}</h3>
          <p className={`plan-state ${one.status === "insufficient_budget" ? "warning-text" : "saved-text"}`}>
            <Icon name={one.status === "insufficient_budget" ? "clock" : "check"}/>
            {one.status === "insufficient_budget" ? `Не хватает ${one.shortfall_minutes} мин` :
              one.status === "already_mastered" ? "Тема уже освоена" : "Помещается в бюджет"}
          </p>
          <dl className="plan-metrics">
            <div><dt>Время на маршрут</dt><dd>{one.total_minutes} мин</dd></div>
            {one.status !== "insufficient_budget" && <div>
              <dt>Останется</dt><dd>{view.budget.remaining_minutes - one.total_minutes} мин</dd>
            </div>}
          </dl>
          <Route steps={one.steps} view={view} empty="Дополнительных занятий не требуется."/>
        </> : <div className="plan-empty">
          <p>Выберите тему, чтобы увидеть маршрут до неё.</p>
          <button className="button text-button" type="button" onClick={edit}>Выбрать тему <Icon name="arrow"/></button>
        </div>}
      </section>

      <section className="plan-result">
        <h2>Несколько целей</h2>
        <p className="section-copy">Цели с наибольшим суммарным весом, которые помещаются в бюджет.</p>
        {many ? <>
          <h3 className="plan-target">{many.selected_goals.length ? many.selected_goals.map((id) => name(view, id)).join(", ") : "Цели пока недостижимы"}</h3>
          <p className={`plan-state ${many.status === "all_goals_reached" ? "saved-text" : "warning-text"}`}>
            <Icon name={many.status === "all_goals_reached" ? "check" : "info"}/>
            {{all_goals_reached: "Достижимы все цели", partial: "Достижима часть целей", none_achievable: "Нужно больше времени"}[many.status]}
          </p>
          <dl className="plan-metrics">
            <div><dt>Вес целей</dt><dd>{many.total_weight}</dd></div>
            <div><dt>Время на план</dt><dd>{many.total_minutes} мин</dd></div>
            <div><dt>Останется</dt><dd>{many.remaining_minutes} мин</dd></div>
          </dl>
          {mastered.length > 0 && <p className="section-copy">
            Уже освоены: <strong>{mastered.map(({topic_id}) => name(view, topic_id)).join(", ")}</strong>.
          </p>}
          <Route steps={many.steps} view={view} empty={many.status === "none_achievable" ?
            "В оставшееся время ни одна цель целиком не помещается." : "Дополнительных занятий не требуется."}/>
          {many.shared_prerequisites.length > 0 && <div className="plan-detail">
            <h3>Общие предпосылки</h3>
            <ul>{many.shared_prerequisites.map((item) => <li key={item.topic_id}>
              {name(view, item.topic_id)} нужна для {item.goal_ids.join(", ")}. Её {item.duration_minutes} мин учтены один раз.
            </li>)}</ul>
          </div>}
          {many.excluded_goals.length > 0 && <div className="plan-detail">
            <h3>Цели вне плана</h3>
            <ul>{many.excluded_goals.map((goal) => <li key={goal.topic_id}>
              <strong>{name(view, goal.topic_id)}</strong>
              <p>{goal.reason === "over_budget" ? `Нужно ${goal.required_minutes} мин. Не хватает ${goal.shortfall_minutes} мин.` :
                `Отдельно займёт ${goal.required_minutes} мин. Выбран набор целей с лучшим сочетанием веса и времени.`}</p>
            </li>)}</ul>
          </div>}
          {many.next_reachable_goal && <div className="plan-detail warning">
            <h3>Ближайшая цель · {name(view, many.next_reachable_goal.topic_id)}</h3>
            <p>Добавьте {many.next_reachable_goal.additional_minutes} мин. Маршрут займёт {many.next_reachable_goal.total_minutes} мин.</p>
            <Route steps={many.next_reachable_goal.steps} view={view} empty="Дополнительных занятий не требуется."/>
          </div>}
        </> : <div className="plan-empty">
          <p>Добавьте темы и задайте их вес, чтобы сравнить варианты.</p>
          <button className="button text-button" type="button" onClick={edit}>Настроить цели <Icon name="arrow"/></button>
        </div>}
      </section>
    </div>
  </div>;
}
