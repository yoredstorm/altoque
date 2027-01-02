import { AltoqueDownloader } from "../plugins/altoqueDownloader";
import { isNativeApp } from "./native";

const WEB_PATTERNS = {
  tap: [16],
  start: [22, 30, 22, 30, 22, 50, 120],
  progress: [26],
  success: [32, 40, 32, 40, 140],
  error: [90, 55, 90, 55, 190],
  partial: [36, 36, 36, 36, 72],
} as const;

type HapticName = keyof typeof WEB_PATTERNS;

function vibrate(pattern: readonly number[]): void {
  if (typeof navigator === "undefined" || typeof navigator.vibrate !== "function") {
    return;
  }
  try {
    navigator.vibrate(Array.from(pattern));
  } catch {
    /* Optional device feedback. */
  }
}

async function nativeHaptic(pattern: HapticName): Promise<void> {
  try {
    await AltoqueDownloader.haptic({ pattern });
  } catch {
    /* Optional device feedback. */
  }
}

function trigger(pattern: HapticName, native = true): void {
  if (isNativeApp()) {
    if (native) void nativeHaptic(pattern);
    return;
  }
  vibrate(WEB_PATTERNS[pattern]);
}

export function vibrateTap(): void {
  trigger("tap");
}

export function vibrateStart(): void {
  // On Android the native queue owns the download lifecycle haptics.
  trigger("start", false);
}

export function vibrateProgress(): void {
  trigger("progress", false);
}

export function vibrateSuccess(): void {
  trigger("success", false);
}

export function vibrateError(): void {
  trigger("error");
}

export function vibratePartial(): void {
  trigger("partial");
}
