type ProgressBarProps = {
  percent: number | null;
  active: boolean;
  state?: "working" | "success" | "error" | "idle";
};

export default function ProgressBar({ percent, active, state = "idle" }: ProgressBarProps) {
  const determined = active && percent != null;
  const indeterminate = active && percent == null;
  const width = determined ? `${Math.min(100, Math.max(0, percent))}%` : "0%";

  return (
    <div
      className={`progress${indeterminate ? " is-indeterminate" : ""}${active ? "" : " is-idle"}`}
      data-state={state}
      role={active ? "progressbar" : undefined}
      aria-hidden={active ? undefined : true}
      aria-valuemin={determined ? 0 : undefined}
      aria-valuemax={determined ? 100 : undefined}
      aria-valuenow={determined ? Math.round(percent ?? 0) : undefined}
      aria-valuetext={
        determined ? `${Math.round(percent ?? 0)}%` : indeterminate ? "En curso" : undefined
      }
    >
      <span className="progress-value" style={{ ["--progress" as string]: width }} />
    </div>
  );
}
