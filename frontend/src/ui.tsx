import {useEffect, useRef, type ReactNode, type RefObject} from "react";
import type {SessionView, TopicId} from "./types";

const icons = {
  book: <><path d="M4 5h5a3 3 0 0 1 3 3v12a3 3 0 0 0-3-3H4z"/><path d="M20 5h-5a3 3 0 0 0-3 3v12a3 3 0 0 1 3-3h5z"/></>,
  guide: <><path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h7m-7 4h7"/></>,
  route: <><circle cx="6" cy="18" r="2"/><circle cx="18" cy="6" r="2"/><path d="M8 18h8a3 3 0 0 0 0-6H8a3 3 0 0 1 0-6h8"/></>,
  settings: <><path d="M5 6h5m4 0h5M5 12h9m4 0h1M5 18h3m4 0h7"/><circle cx="12" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="10" cy="18" r="2"/></>,
  chart: <path d="M4 4v16h16M8 15v-4m5 4V8m5 7V5"/>,
  plus: <path d="M12 5v14M5 12h14"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  arrow: <path d="M4 12h15m-6-6 6 6-6 6"/>,
  down: <path d="m6 9 6 6 6-6"/>,
  check: <path d="m5 12 4 4L19 6"/>,
  clock: <><circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/></>,
  info: <><circle cx="12" cy="12" r="8"/><path d="M12 11v5m0-8v.1"/></>,
  refresh: <><path d="M20 11a8 8 0 1 0-2 6m2-11v5h-5"/></>,
};

export function Icon({name}: {name: keyof typeof icons}) {
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{icons[name]}</svg>;
}

export function topicName(view: SessionView, id: TopicId) {
  return view.topics.find((topic) => topic.id === id)?.title ?? id;
}

export function Field({id, label, error, className = "", children}: {
  id: string;
  label: string;
  error?: string;
  className?: string;
  children: (props: {id: string; "aria-invalid"?: true; "aria-describedby"?: string}) => ReactNode;
}) {
  const errorId = error ? id + "-error" : undefined;
  return <div className={`field ${className}`}>
    <label htmlFor={id}>{label}</label>
    {children({id, "aria-invalid": error ? true : undefined, "aria-describedby": errorId})}
    {error && <span className="field-error" id={errorId}>{error}</span>}
  </div>;
}

export function useInvalidFocus(form: RefObject<HTMLFormElement | null>, validation: number, busy: boolean) {
  useEffect(() => {
    if (!validation || busy) return;
    const field = form.current?.querySelector<HTMLElement>('[aria-invalid="true"]');
    if (!field) return;
    const details = field.closest("details");
    if (details) details.open = true;
    field.focus({preventScroll: true});
    field.scrollIntoView({block: "center"});
  }, [form, validation, busy]);
}

export function Alert({message, retry, busy, focus}: {message: string; retry?: () => void; busy?: boolean; focus?: boolean}) {
  const alert = useRef<HTMLDivElement>(null);
  useEffect(() => {if (focus && !busy) alert.current?.focus();}, [message, busy, focus]);
  return <div className="alert" role="alert" tabIndex={focus ? -1 : undefined} ref={alert}>
    <Icon name="info"/>
    <span>{message}</span>
    {retry && <button className="button outline" type="button" onClick={retry} disabled={busy}>Повторить</button>}
  </div>;
}
