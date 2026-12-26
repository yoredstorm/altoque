function vibrate(pattern: number | number[]): void {
  if (typeof navigator === "undefined" || typeof navigator.vibrate !== "function") {
    return;
  }
  navigator.vibrate(pattern);
}

export function vibrateSuccess(): void {
  vibrate(40);
}

export function vibrateError(): void {
  vibrate([30, 40, 30]);
}
