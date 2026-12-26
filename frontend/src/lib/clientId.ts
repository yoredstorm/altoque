const KEY = "altoque-client";

export function browserClientId(): string {
  try {
    const existing = localStorage.getItem(KEY);
    if (existing && /^[A-Za-z0-9_-]{8,80}$/.test(existing)) {
      return existing;
    }
    const created = crypto.randomUUID?.() ?? `c${Date.now().toString(16)}${Math.random().toString(16).slice(2)}`;
    localStorage.setItem(KEY, created);
    return created;
  } catch {
    return `c${Date.now().toString(16)}${Math.random().toString(16).slice(2, 10)}`;
  }
}
