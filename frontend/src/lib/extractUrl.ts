const URL_RE = /https:\/\/[^\s<>"']+/gi;
const TRAILING_PUNCTUATION = /[.,);\]!?>"']+$/;

export function extractUrlFromText(text: string): string | null {
  return extractUrlsFromText(text)[0] ?? null;
}

export function extractUrlsFromText(text: string): string[] {
  const matches = text.trim().match(URL_RE) ?? [];
  const urls: string[] = [];
  for (const match of matches) {
    const cleaned = match.replace(TRAILING_PUNCTUATION, "");
    if (!urls.includes(cleaned)) {
      urls.push(cleaned);
    }
  }
  return urls;
}
