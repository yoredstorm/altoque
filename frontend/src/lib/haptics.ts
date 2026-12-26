function vibrate(pattern: number | number[]): void {
  if (typeof navigator === "undefined" || typeof navigator.vibrate !== "function") {
    return;
  }
  navigator.vibrate(pattern);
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
  vibrate([30, 40, 30]);
}

export function vibrateCancel(): void {
  vibrate([16, 28, 16]);
}
