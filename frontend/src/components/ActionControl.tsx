import { useRef, useEffect } from "react";
import ProgressBar from "./ProgressBar";

export type ActionPhase =
  | "idle"
  | "reading"
  | "working"
  | "transferring"
  | "success"
  | "partial"
  | "error"
  | "cancelled";

type ActionControlProps = {
  phase: ActionPhase;
  label: string;
  percent: number | null;
  busy: boolean;
  onOptions: () => void;
  onActivate: () => void;
};

export default function ActionControl({
  phase,
  label,
  percent,
  busy,
  onOptions,
  onActivate,
}: ActionControlProps) {
  const timer = useRef<number | undefined>(undefined);
  const held = useRef(false);
  const stop = () => window.clearTimeout(timer.current);
  useEffect(() => stop, []);
  const progressState =
    phase === "success" ? "success" : phase === "error" ? "error" : busy ? "working" : "idle";

  return (
    <div className="action-block">
      <button
        type="button"
        className="action-btn"
        data-phase={phase}
        aria-busy={busy}
        aria-label={label}
        aria-disabled={busy}
        aria-keyshortcuts="Shift+F10"
        onPointerDown={(event) => {
          held.current = false;
          if (busy || event.button !== 0) return;
          const el = event.currentTarget;
          const box = el.getBoundingClientRect();
          el.style.transformOrigin = event.clientX - box.left + "px " + (event.clientY - box.top) + "px";
          stop();
          timer.current = window.setTimeout(() => {
            held.current = true;
            onOptions();
          }, 520);
        }}
        onPointerUp={stop}
        onPointerLeave={stop}
        onPointerCancel={stop}
        onContextMenu={(event) => {
          event.preventDefault();
          stop();
          if (!busy) onOptions();
        }}
        onClick={(event) => {
          if (!busy && (!held.current || !event.detail)) onActivate();
        }}
      >
        <ActionIcon phase={phase} />
        <span className="action-label">{label}</span>
      </button>
      <ProgressBar percent={percent} active={busy || phase === "success"} state={progressState} />
    </div>
  );
}

function ActionIcon({ phase }: { phase: ActionPhase }) {
  if (phase === "success") {
    return (
      <svg className="action-icon" viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M5 12.5 10 17.5 19 7.5"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    );
  }

  if (phase === "error" || phase === "partial") {
    return (
      <svg className="action-icon" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M12 8v5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
        <circle cx="12" cy="16.2" r="1.1" fill="currentColor" />
        <path
          d="M12 4.8 20.2 19H3.8L12 4.8Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinejoin="round"
        />
      </svg>
    );
  }

  return (
    <svg className="action-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 4v10" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
      <path
        d="M8.2 10.4 12 14.3l3.8-3.9"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path d="M5 18.5h14" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}
