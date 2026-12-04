import type {Dataset, EditInputs, FieldIssue, SessionView, TopicEdit} from "./types";

type TopicDraft = {title: string; duration: string; prerequisites: string[]};
export type GoalDraft = {topic_id: string; weight: string};
export type InputDraft = {
  budget: string;
  goal: string;
  goals: GoalDraft[];
  scores: Record<string, string>;
  topics: Record<string, TopicDraft>;
};

export function draftFromView(view: Pick<SessionView, "inputs" | "scores" | "topics">): InputDraft {
  return {
    budget: String(view.inputs.budget_minutes),
    goal: view.inputs.goal_topic_id ?? "",
    goals: view.inputs.weighted_goals.map((goal) => ({...goal, weight: String(goal.weight)})),
    scores: Object.fromEntries(view.topics.map(({id}) => [id, String(view.scores[id] ?? "")])),
    topics: Object.fromEntries(view.topics.map((topic) => [topic.id, {
      title: topic.title,
      duration: String(topic.duration_minutes),
      prerequisites: [...topic.prerequisite_ids],
    }])),
  };
}

export function draftFromPreset(dataset: Dataset, budget: number): InputDraft {
  return draftFromView({
    inputs: {budget_minutes: budget, goal_topic_id: null, weighted_goals: dataset.default_goals},
    scores: dataset.initial_scores,
    topics: dataset.topics,
  });
}

export function rebaseDraft(draft: InputDraft, previous: SessionView, fresh: SessionView): InputDraft {
  const before = draftFromView(previous);
  const next = draftFromView(fresh);
  if (draft.budget !== before.budget) next.budget = draft.budget;
  if (draft.goal !== before.goal) next.goal = draft.goal;
  if (JSON.stringify(draft.goals) !== JSON.stringify(before.goals)) next.goals = draft.goals;
  for (const id of Object.keys(next.topics)) {
    if (draft.scores[id] !== before.scores[id]) next.scores[id] = draft.scores[id];
    for (const key of ["title", "duration"] as const) {
      if (draft.topics[id][key] !== before.topics[id][key]) next.topics[id][key] = draft.topics[id][key];
    }
    const prerequisites = draft.topics[id].prerequisites;
    if (JSON.stringify(prerequisites) !== JSON.stringify(before.topics[id].prerequisites)) {
      next.topics[id].prerequisites = prerequisites;
    }
  }
  return next;
}

export function readInteger(raw: string, path: string, min: number, max: number, issues: FieldIssue[]) {
  const text = raw.trim();
  const value = Number(text);
  const message = !text ? "Заполните поле." :
    !/^[+-]?\d+$/.test(text) || !Number.isInteger(value) ? "Введите целое число." :
    value < min ? `Минимум ${min}.` :
    value > max ? `Максимум ${max.toLocaleString("ru-RU")}.` : "";
  if (message) issues.push({path, code: "invalid_value", message});
  return value;
}

export function prepareInputEdit(view: SessionView, draft: InputDraft) {
  const issues: FieldIssue[] = [];
  const changes: Omit<EditInputs, "request_id" | "expected_revision"> = {};
  const budget = readInteger(draft.budget, "/budget_minutes", view.budget.spent_minutes, 10_080, issues);
  if (budget !== view.inputs.budget_minutes) changes.budget_minutes = budget;

  const goal = draft.goal || null;
  if (goal !== view.inputs.goal_topic_id) changes.goal_topic_id = goal;
  const goals = draft.goals.map(({topic_id, weight}, i) => ({
    topic_id,
    weight: readInteger(weight, `/weighted_goals/${i}/weight`, 1, 1_000_000, issues),
  }));
  const sortedGoals = [...goals].sort((first, second) => first.topic_id.localeCompare(second.topic_id, "en"));
  if (JSON.stringify(sortedGoals) !== JSON.stringify(view.inputs.weighted_goals)) changes.weighted_goals = goals;

  const topics: TopicEdit[] = [];
  const scores: NonNullable<EditInputs["score_updates"]> = {};
  for (const topic of view.topics) {
    const id = topic.id;
    const values = draft.topics[id];
    const rawScore = draft.scores[id];
    const score = rawScore.trim() ? readInteger(rawScore, `/score_updates/${id}`, 0, 100, issues) : null;
    if (score !== view.scores[id]) scores[id] = score;

    const edit: TopicEdit = {topic_id: id};
    const title = values.title.trim();
    const duration = readInteger(values.duration, `/topics/${id}/duration_minutes`, 1, 10_080, issues);
    const prerequisites = [...values.prerequisites].sort();
    if (title !== topic.title) edit.title = title;
    if (duration !== topic.duration_minutes) edit.duration_minutes = duration;
    if (JSON.stringify(prerequisites) !== JSON.stringify(topic.prerequisite_ids)) edit.prerequisite_ids = prerequisites;
    if (Object.keys(edit).length > 1) topics.push(edit);
  }
  if (Object.keys(scores).length) changes.score_updates = scores;
  if (topics.length) changes.topic_edits = topics;
  return {changes, issues};
}

export function inputIssuePaths(issues: FieldIssue[], body: EditInputs): FieldIssue[] {
  return issues.map((issue) => {
    const topicField = issue.path.match(/^\/topic_edits\/(\d+)\/(title|duration_minutes|prerequisite_ids)(?:\/\d+)?$/);
    if (!topicField) return issue;
    const topic = body.topic_edits?.[Number(topicField[1])];
    return topic ? {...issue, path: `/topics/${topic.topic_id}/${topicField[2]}`} : issue;
  });
}
