const URL_RE = /https:\/\/[^\s<>"']+/i;
const TRAILING_PUNCTUATION = /[.,);\]!?>"']+$/;

export function extractUrlFromText(text: string): string | null {
  const match = text.trim().match(URL_RE);
  if (!match) {
    return null;
  }
  return match[0].replace(TRAILING_PUNCTUATION, "");
}
