import { Haptics, ImpactStyle, NotificationType } from "@capacitor/haptics";
import { isNativeApp } from "./native";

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

async function nativeImpact(style: ImpactStyle): Promise<void> {
  try {
    await Haptics.impact({ style });
  } catch {
    /* Optional device feedback. */
  }
}

async function nativeNotify(type: NotificationType): Promise<void> {
  try {
    await Haptics.notification({ type });
  } catch {
    /* Optional device feedback. */
  }
}

async function nativeVibrate(duration: number): Promise<void> {
  try {
    await Haptics.vibrate({ duration });
  } catch {
    /* Optional device feedback. */
  }
}

export function vibrateTap(): void {
  if (isNativeApp()) {
    void nativeImpact(ImpactStyle.Light);
    return;
  }
  vibrate(12);
}

export function vibrateProgress(): void {
  if (isNativeApp()) {
    void nativeVibrate(10);
    return;
  }
  vibrate(10);
}

export function vibrateSuccess(): void {
  if (isNativeApp()) {
    void nativeNotify(NotificationType.Success);
    return;
  }
  vibrate([22, 36, 28]);
}

export function vibrateError(): void {
  if (isNativeApp()) {
    void nativeNotify(NotificationType.Error);
    return;
  }
  vibrate(65);
}

export function vibratePartial(): void {
  if (isNativeApp()) {
    void nativeVibrate(32);
    return;
  }
  vibrate(32);
}
