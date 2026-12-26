import type { JobHandle } from "./download";

const key = "altoque-pending";
const recent = new Map<string, number>();

export function duplicate(url: string, mode: string) {
  for (const [id, until] of recent) if (until <= Date.now()) recent.delete(id);
  return recent.has(mode + url);
}

export function remember(url: string, mode: string) {
  recent.set(mode + url, Date.now() + 180000);
}

export function pocket(job?: JobHandle | null): JobHandle | null {
  try {
    if (job) localStorage.setItem(key, JSON.stringify({ job, until: Date.now() + 600000 }));
    const saved = JSON.parse(localStorage.getItem(key) || "null");
    if (job !== null && saved?.until > Date.now()) return saved.job;
    localStorage.removeItem(key);
  } catch {
    /* Storage may be disabled in private browsing. */
  }
  return null;
}
