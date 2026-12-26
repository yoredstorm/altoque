type OrbitRingProps = {
  status: "idle" | "working" | "success" | "error";
  percent: number | null;
};

const RADIUS = 46;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export default function OrbitRing({ status, percent }: OrbitRingProps) {
  const determined = status === "working" && percent != null;
  const clamped = determined ? Math.min(100, Math.max(0, percent)) : 0;
  const offset = determined ? CIRCUMFERENCE * (1 - clamped / 100) : CIRCUMFERENCE;
  const indeterminate = status === "working" && percent == null;

  return (
    <svg className="orbit-ring" viewBox="0 0 100 100" aria-hidden="true" data-status={status}>
      <circle className="orbit-track" cx="50" cy="50" r={RADIUS} />
      <circle
        className={`orbit-value${indeterminate ? " is-indeterminate" : ""}`}
        cx="50"
        cy="50"
        r={RADIUS}
        strokeDasharray={
          determined
            ? `${CIRCUMFERENCE} ${CIRCUMFERENCE}`
            : indeterminate
              ? `${CIRCUMFERENCE * 0.22} ${CIRCUMFERENCE}`
              : `${CIRCUMFERENCE} ${CIRCUMFERENCE}`
        }
        strokeDashoffset={
          status === "success" || status === "error" ? 0 : determined ? offset : CIRCUMFERENCE
        }
      />
    </svg>
  );
}
