function vibrate(pattern: number | number[]): void {
  if (typeof navigator === "undefined" || typeof navigator.vibrate !== "function") {
    return;
  }
  try {
    navigator.vibrate(pattern);
  } catch {
    /* Optional device feedback. */
  }
}

export function vibrateTap(): void {
  vibrate(12);
}

export function vibrateProgress(): void {
  vibrate(10);
}

export function vibrateSuccess(): void {
  vibrate([22, 36, 28]);
}

export function vibrateError(): void {
  vibrate(65);
}

export function vibratePartial(): void {
  vibrate(32);
}
