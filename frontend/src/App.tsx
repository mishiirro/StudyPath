import {useEffect, useRef, useState} from "react";
import {api, apiMode, historyFor, makeMutation, newRequestId} from "./api";
import {ApiError} from "./errors";
import {Attempt, type AnswerFeedback} from "./Attempt";
import {Experiments} from "./Experiments";
import {Goals} from "./Goals";
import {Guide} from "./Guide";
import {Inputs} from "./Inputs";
import {PlacementResult, PlacementTest} from "./Placement";
import {Start} from "./Start";
import {draftFromPreset, draftFromView, inputIssuePaths, prepareInputEdit, readInteger, rebaseDraft, type InputDraft} from "./inputDraft";
import {Alert, Field, Icon} from "./ui";
import headerIllustration from "./assets/study-header.svg";
import type {
  CreateSession, Dataset, DatasetId, EditInputs, FieldIssue, HistoryEvent, PlacementAnswers, PlacementQuestion,
  SessionView, StartMode, SubmitAnswer, SubmitPlacement, TaskKind, TaskView, TopicId,
} from "./types";

const pages = {
  guide: {label: "Инструкция", icon: "guide"},
  attempt: {label: "Моя попытка", icon: "book"},
  placement: {label: "Результаты теста", icon: "chart"},
  goals: {label: "Планы целей", icon: "route"},
  inputs: {label: "Входные данные", icon: "settings"},
  experiments: {label: "Эксперименты", icon: "chart"},
} as const;

type Page = keyof typeof pages;
type PendingMutation =
  | {kind: "create"; body: CreateSession; destination?: Page}
  | {kind: "placement"; datasetId: DatasetId; body: SubmitPlacement}
  | {kind: "answer"; sessionId: string; taskKind: TaskKind; topicId: TopicId; body: SubmitAnswer}
  | {kind: "inputs"; sessionId: string; body: EditInputs};

type ActivePlacement = {
  datasetId: DatasetId;
  budget: number;
  questions: PlacementQuestion[];
  index: number;
  answers: PlacementAnswers;
};

const demoDataset = "extended-a-e";
const demoBudget = 40;
const defaultBudget = 35;

const activeSessionKey = "studypath.activeSession";
const sessionListKey = "studypath.sessionList";

function readSessionIds(): string[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(sessionListKey) || "[]");
    return Array.isArray(stored) ? stored.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

function rememberSession(id: string) {
  const ids = [id, ...readSessionIds().filter((item) => item !== id)];
  localStorage.setItem(activeSessionKey, id);
  localStorage.setItem(sessionListKey, JSON.stringify(ids));
  return ids;
}

function errorMessage(error: unknown) {
  if (error instanceof ApiError && error.status === 0) return "Связь прервалась. Проверьте подключение и повторите действие.";
  return error instanceof Error ? error.message : "Произошла ошибка. Попробуйте ещё раз.";
}

function Header({openGuide, disabled}: {openGuide?: () => void; disabled?: boolean} = {}) {
  return <header className="topbar">
    <div className="topbar-inner">
      <div className="brand">
        <span className="brand-mark"><Icon name="book"/></span>
        <span className="brand-name">StudyPath<small>ПЛАН ПОДГОТОВКИ</small></span>
      </div>
      <div className="team-credit">
        <p>Команда <strong>Wellest Team</strong></p>
        <p>Разработчики <strong>Шамиль Мирас и Ихсанов Нурсултан</strong></p>
      </div>
      <img className="header-visual" src={headerIllustration} alt="" aria-hidden="true"/>
      <div className="topbar-actions">
        {openGuide && <button type="button" className="button text-button" disabled={disabled} onClick={openGuide}>
          <Icon name="guide"/> Инструкция
        </button>}
        {apiMode === "mock" && <span className="mock-label">Демо-режим</span>}
      </div>
    </div>
  </header>;
}

export default function App() {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [view, setView] = useState<SessionView | null>(null);
  const [events, setEvents] = useState<HistoryEvent[]>([]);
  const [sessionIds, setSessionIds] = useState(readSessionIds);
  const [page, setPage] = useState<Page>("attempt");
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [standaloneGuide, setStandaloneGuide] = useState(false);
  const [datasetId, setDatasetId] = useState<DatasetId>("base-a-d");
  const [profile, setProfile] = useState<StartMode>("preset");
  const [placement, setPlacement] = useState<ActivePlacement | null>(null);
  const [testing, setTesting] = useState(false);
  const [startBudget, setStartBudget] = useState(String(defaultBudget));
  const [draft, setDraft] = useState<InputDraft | null>(null);
  const [task, setTask] = useState<TaskView | null>(null);
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<AnswerFeedback | null>(null);
  const [error, setError] = useState("");
  const [issues, setIssues] = useState<FieldIssue[]>([]);
  const [validation, setValidation] = useState(0);
  const [saved, setSaved] = useState(false);
  const [inputNote, setInputNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [pendingKind, setPendingKind] = useState<PendingMutation["kind"] | null>(null);
  const pendingMutation = useRef<PendingMutation | null>(null);
  const pageHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    pageHeading.current?.focus({preventScroll: true});
  }, [page, loading, creating, testing, standaloneGuide, view?.session_id]);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const available = await api.getDatasets();
        if (!active) return;
        setDatasets(available);
        const id = localStorage.getItem(activeSessionKey);
        if (!id) return;
        const current = await api.getSession(id).catch(() => null);
        if (!current || !active) return;
        setView(current);
        setDraft(draftFromView(current));
        const history = await historyFor(current);
        if (active) setEvents(history);
      } catch (reason) {
        if (active) setError(errorMessage(reason));
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {active = false;};
  }, []);

  const issue = (path: string) => [...new Set(issues.filter((item) => item.path === path).map((item) => item.message))].join(" ");

  function navigate(next: Page) {
    setPage(next);
    window.scrollTo(0, 0);
  }

  function clearFeedback() {
    setError("");
    setIssues([]);
  }

  function showFieldErrors(problems: FieldIssue[]) {
    setIssues(problems);
    setValidation((count) => count + 1);
  }

  async function refreshHistory(snapshot: SessionView) {
    try {
      setEvents(await historyFor(snapshot));
    } catch {
      setError("Не удалось загрузить историю попытки.");
    }
  }

  function applySession(next: SessionView) {
    setView(next);
    setDraft(draftFromView(next));
    setSaved(false);
    setInputNote("");
  }

  async function runMutation(operation: PendingMutation, retrying = false) {
    if (busy || (pendingMutation.current && !retrying)) return;
    pendingMutation.current = operation;
    setPendingKind(null);
    clearFeedback();
    setBusy(true);
    try {
      if (operation.kind === "create" || operation.kind === "placement") {
        const next = operation.kind === "placement"
          ? await api.submitPlacement(operation.datasetId, operation.body)
          : await api.createSession(operation.body);
        applySession(next);
        setEvents([]);
        setSessionIds(rememberSession(next.session_id));
        setCreating(false);
        setTask(null);
        setResult(null);
        if (operation.kind === "placement" || !operation.destination) setPlacement(null);
        setTesting(false);
        setStandaloneGuide(false);
        navigate(operation.kind === "placement" ? "placement" : operation.destination ?? "attempt");
        await refreshHistory(next);
      } else if (operation.kind === "answer") {
        const response = await api.submitAnswer(operation.sessionId, operation.taskKind, operation.body);
        applySession(response.session);
        setResult({
          correct: response.correct, score: response.score, explanation: response.explanation,
          minutes: response.minutes_charged, topicId: response.topic_id, kind: operation.taskKind,
        });
        setTask(null);
        setAnswer("");
        await refreshHistory(response.session);
      } else {
        const next = await api.patchInputs(operation.sessionId, operation.body);
        applySession(next);
        setSaved(true);
        setTask(null);
        setResult(null);
        navigate("goals");
        await refreshHistory(next);
      }
      pendingMutation.current = null;
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 0) {
        setPendingKind(operation.kind);
        setError(errorMessage(reason));
        return;
      }
      pendingMutation.current = null;
      if (reason instanceof ApiError && reason.status === 409 && (operation.kind === "inputs" || operation.kind === "answer")) {
        const fresh = await api.getSession(operation.sessionId).catch(() => null);
        if (fresh) {
          if (operation.kind === "inputs") {
            if (view && draft) {
              setView(fresh);
              setDraft(rebaseDraft(draft, view, fresh));
            } else {
              applySession(fresh);
            }
            setError("Эта попытка изменилась в другом окне. Проверьте свои правки и сохраните ещё раз.");
          } else {
            applySession(fresh);
            const nextTask = await api.getTask(operation.sessionId, operation.taskKind, operation.topicId).catch(() => null);
            setTask(nextTask);
            setError("Попытка обновилась. Проверьте задание перед отправкой ответа.");
          }
          await refreshHistory(fresh);
          return;
        }
      }
      if (reason instanceof ApiError && reason.fields.length) {
        const fieldIssues = operation.kind === "inputs" ? inputIssuePaths(reason.fields, operation.body) : reason.fields;
        showFieldErrors(fieldIssues);
        if ((operation.kind === "inputs" || operation.kind === "create") && fieldIssues.every((item) => item.path && item.path !== "/")) return;
      }
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  function retryMutation() {
    if (pendingMutation.current) void runMutation(pendingMutation.current, true);
  }

  async function create() {
    if (busy || pendingMutation.current) return;
    const problems: FieldIssue[] = [];
    const budget = readInteger(startBudget, "/budget_minutes", 0, 10_080, problems);
    clearFeedback();
    if (problems.length) {
      showFieldErrors(problems);
      return;
    }
    if (profile !== "placement") {
      void runMutation({kind: "create", body: {
        request_id: newRequestId(), dataset_id: datasetId, profile, budget_minutes: budget,
      }});
      return;
    }
    if (placement?.datasetId === datasetId) {
      setPlacement({...placement, budget});
      setTesting(true);
      return;
    }
    setBusy(true);
    try {
      const questions = await api.getPlacementTest(datasetId);
      setPlacement({datasetId, budget, questions, answers: {}, index: 0});
      setTesting(true);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  function submitPlacement(answers: PlacementAnswers) {
    if (!placement) return;
    void runMutation({
      kind: "placement",
      datasetId: placement.datasetId,
      body: {request_id: newRequestId(), budget_minutes: placement.budget, answers},
    });
  }

  async function openSession(id: string) {
    if (busy || pendingMutation.current) return;
    clearFeedback();
    setBusy(true);
    try {
      const next = await api.getSession(id);
      const history = await historyFor(next);
      applySession(next);
      setEvents(history);
      setSessionIds(rememberSession(id));
      if (page === "placement" && !next.placement) navigate("attempt");
      setTask(null);
      setResult(null);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function openTask(kind: TaskKind, topicId: TopicId) {
    if (!view || busy || pendingMutation.current) return;
    clearFeedback();
    setBusy(true);
    try {
      setTask(await api.getTask(view.session_id, kind, topicId));
      setAnswer("");
      setResult(null);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  function submitAnswer() {
    if (!view || !task || busy || pendingMutation.current) return;
    void runMutation({
      kind: "answer", sessionId: view.session_id, taskKind: task.kind, topicId: task.topic_id,
      body: {...makeMutation(task.revision), task_id: task.task_id, answer},
    });
  }

  function saveInputs(simulateConflict = false) {
    if (!view || !draft || busy || pendingMutation.current) return;
    clearFeedback();
    setSaved(false);
    setInputNote("");
    const {changes, issues: problems} = prepareInputEdit(view, draft);
    if (problems.length) {
      showFieldErrors(problems);
      return;
    }
    if (!Object.keys(changes).length && !simulateConflict) {
      setDraft(draftFromView(view));
      navigate("goals");
      return;
    }
    void runMutation({
      kind: "inputs", sessionId: view.session_id,
      body: {...makeMutation(view.revision + Number(simulateConflict)), ...changes},
    });
  }

  function openDemo() {
    void runMutation({kind: "create", destination: "inputs", body: {
      request_id: newRequestId(), dataset_id: demoDataset, profile: "preset", budget_minutes: demoBudget,
    }});
  }

  function loadInputDraft(next: InputDraft, message: string) {
    clearFeedback();
    setDraft(next);
    setSaved(false);
    setInputNote(message);
  }

  function changeDraft(next: InputDraft, path: string) {
    setDraft(next);
    setSaved(false);
    setInputNote("");
    setIssues((previous) => previous.filter((item) => {
      if (item.path === path) return false;
      if (path.endsWith("/prerequisite_ids") && item.code === "cycle" && item.path.endsWith("/prerequisite_ids")) return false;
      return !(path.startsWith("/weighted_goals/") && path.endsWith("/topic_id") && item.code === "duplicate");
    }));
  }

  function removeGoal(index: number) {
    if (!draft) return;
    changeDraft({...draft, goals: draft.goals.filter((_, i) => index !== i)}, "");
    setIssues((previous) => previous.flatMap((item) => {
      const match = item.path.match(/^\/weighted_goals\/(\d+)\/(.+)$/);
      if (!match) return [item];
      const row = Number(match[1]);
      if (row === index || item.code === "duplicate") return [];
      return [row > index ? {...item, path: `/weighted_goals/${row - 1}/${match[2]}`} : item];
    }));
  }

  const paused = busy || pendingKind !== null;
  const retry = pendingKind ? retryMutation : undefined;
  const demoDisabled = paused || !datasets.some((item) => item.id === demoDataset);
  const openGuide = () => {
    clearFeedback();
    setStandaloneGuide(true);
    window.scrollTo(0, 0);
  };
  if (loading) return <><Header/><main className="loading-page"><p role="status">Открываем StudyPath…</p></main></>;
  if (standaloneGuide) return <><Header/><main className="main standalone-guide">
    <header className="page-heading standalone-guide-heading">
      <h1 ref={pageHeading} tabIndex={-1}>Инструкция</h1>
      <button type="button" className="button outline" disabled={paused} onClick={() => {
        clearFeedback();
        setStandaloneGuide(false);
        window.scrollTo(0, 0);
      }}>Вернуться</button>
    </header>
    {error && <Alert message={error} retry={retry} busy={busy}/>}
    <Guide openDemo={openDemo} demoDisabled={demoDisabled}/>
  </main></>;
  if (testing && placement) return <><Header openGuide={openGuide} disabled={paused}/><PlacementTest questions={placement.questions}
    index={placement.index} answers={placement.answers}
    move={(index) => setPlacement({...placement, index})}
    select={(id, option) => setPlacement({...placement, answers: {...placement.answers, [id]: option}})}
    submit={submitPlacement} busy={busy} paused={paused} error={error} retry={retry}
    cancel={() => {setTesting(false); clearFeedback(); window.scrollTo(0, 0);}}/></>;
  if (!view || creating) return <><Header openGuide={openGuide} disabled={paused}/><Start headingRef={pageHeading}
    resumePlacement={placement?.datasetId === datasetId && Object.keys(placement.answers).length > 0}
    datasets={datasets} datasetId={datasetId} setDatasetId={setDatasetId} profile={profile} setProfile={setProfile}
    budget={startBudget} setBudget={(value) => {setStartBudget(value); setIssues([]);}} busy={busy} paused={paused}
    error={error} budgetError={issue("/budget_minutes")} validation={validation} create={() => void create()} retry={retry}
    back={view ? () => {setCreating(false); clearFeedback();} : undefined}
  /></>;

  const dirty = draft && JSON.stringify(draft) !== JSON.stringify(draftFromView(view));
  const saveStatus = busy ? "Проверяем данные…" : saved ? "Изменения сохранены" :
    issues.length ? "Проверьте выделенные поля" : pendingKind === "inputs" ? "Ожидает повтора" :
    inputNote || (dirty ? "Есть несохранённые изменения" : "Изменений нет");
  const dataset = datasets.find((item) => item.id === view.dataset_id);

  return <><Header/><div className="workspace">
    <aside className="sidebar">
      <div className="rail-content">
        <div className="session-controls">
          <Field id="active-attempt" label="Попытка">
            {(props) => <select {...props} disabled={paused} value={view.session_id} onChange={(event) => void openSession(event.target.value)}>
              {[view.session_id, ...sessionIds.filter((id) => id !== view.session_id)].map((id) =>
                <option key={id} value={id}>{id === view.session_id ? "Текущая" : `Попытка ${id.slice(0, 8)}`}</option>)}
            </select>}
          </Field>
          <button className="button outline" disabled={paused} onClick={() => {
            setCreating(true);
            clearFeedback();
            window.scrollTo(0, 0);
          }}><Icon name="plus"/> Новая попытка</button>
        </div>
        <nav aria-label="Разделы StudyPath">
          {(Object.keys(pages) as Page[]).filter((key) => key !== "placement" || view.placement).map((key) => <button type="button" key={key} className="nav-link"
            aria-current={page === key ? "page" : undefined} disabled={busy} onClick={() => navigate(key)}>
            <Icon name={pages[key].icon}/>{pages[key].label}
          </button>)}
        </nav>
        {dataset && <p className="current-dataset">{dataset.title}</p>}
      </div>
    </aside>

    <main className={`main page-${page}`}>
      <header className="page-heading">
        <h1 ref={pageHeading} tabIndex={-1}>{pages[page].label}</h1>
        {page === "inputs" && <p>Измените условия попытки и пересчитайте маршрут.</p>}
        {page === "goals" && <p>Сравните маршрут до одной темы и план, который распределяет время между целями.</p>}
        {page === "experiments" && <p>Сравните три способа планирования на одних и тех же учебных сценариях.</p>}
      </header>
      {error && <Alert message={error} retry={retry} busy={busy} focus={page === "inputs"}/>}
      {page === "guide" && <Guide openDemo={openDemo} demoDisabled={demoDisabled}/>}
      {page === "attempt" && <Attempt view={view} events={events} task={task} answer={answer} setAnswer={setAnswer}
        result={result} busy={paused} openTask={openTask} send={submitAnswer} clearResult={() => setResult(null)}/>}
      {page === "placement" && view.placement && <PlacementResult report={view.placement}
        threshold={view.mastery_threshold} status={view.recommendation.status} start={() => navigate("attempt")} editBudget={() => navigate("inputs")}/>}
      {page === "goals" && <Goals view={view} edit={() => navigate("inputs")}/>}
      {page === "inputs" && draft && <Inputs view={view} draft={draft} change={changeDraft} removeGoal={removeGoal}
        issue={issue} validation={validation} save={saveInputs}
        canReset={Boolean(dirty || issues.length)} canRestore={Boolean(dataset)}
        reset={() => loadInputDraft(draftFromView(view), "Восстановлены последние сохранённые значения.")}
        restore={() => {
          if (!dataset) return;
          const budget = Math.max(dataset.id === demoDataset ? demoBudget : defaultBudget, view.budget.spent_minutes);
          loadInputDraft(draftFromPreset(dataset, budget), "Учебный пример загружен. Пересчитайте маршрут, чтобы применить его.");
        }}
        busy={paused} saving={busy} status={saveStatus} saved={saved}/>}
      {page === "experiments" && <Experiments/>}
    </main>
  </div></>;
}
