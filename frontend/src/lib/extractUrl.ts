const URL_RE = /https?:\/\/[^\s<>"']+/gi;
const TRAILING_PUNCTUATION = /[.,);\]!?>"']+$/;
const WRAPPER_HOSTS = new Set([
  "l.instagram.com",
  "l.facebook.com",
  "lm.facebook.com",
  "t.co",
  "bit.ly",
  "tinyurl.com",
  "fb.me",
  "goo.gl",
  "ow.ly",
  "is.gd",
  "cutt.ly",
  "shorturl.at",
  "lnkd.in",
  "buff.ly",
  "rebrand.ly",
]);
const WRAPPER_KEYS = ["u", "url", "q", "to", "redirect", "next", "target"];

function unwrapKnownWrapper(raw: string): string {
  let current = raw;
  for (let hop = 0; hop < 4; hop++) {
    let parsed: URL;
    try {
      parsed = new URL(current);
    } catch {
      return current;
    }
    if (!WRAPPER_HOSTS.has(parsed.hostname.toLowerCase())) return current;
    let next: string | null = null;
    for (const key of WRAPPER_KEYS) {
      const value = parsed.searchParams.get(key);
      if (value && /^https?:\/\//i.test(value.trim())) {
        next = value.trim();
        break;
      }
    }
    if (!next || next === current) return current;
    current = next;
  }
  return current;
}

export function extractUrlFromText(text: string): string | null {
  return extractUrlsFromText(text)[0] ?? null;
}

export function extractUrlsFromText(text: string): string[] {
  const matches = text.trim().match(URL_RE) ?? [];
  const urls: string[] = [];
  for (const match of matches) {
    const cleaned = unwrapKnownWrapper(match.replace(TRAILING_PUNCTUATION, ""));
    if (!urls.includes(cleaned)) {
      urls.push(cleaned);
    }
  }
  return urls;
}
