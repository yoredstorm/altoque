export type Tilt = { x: number; y: number };

type OrientationPermission = "granted" | "denied" | "default";

type DeviceOrientationConstructor = typeof DeviceOrientationEvent & {
  requestPermission?: () => Promise<OrientationPermission>;
};

const REST_BETA = 52;

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function isLowEndDevice(): boolean {
  if (typeof navigator === "undefined") {
    return false;
  }
  const cores = navigator.hardwareConcurrency || 8;
  const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory;
  return cores <= 4 || (typeof memory === "number" && memory <= 4);
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function tiltFromPointer(clientX: number, clientY: number, width: number, height: number): Tilt {
  const safeWidth = Math.max(width, 1);
  const safeHeight = Math.max(height, 1);
  return {
    x: clamp((clientX / safeWidth) * 2 - 1, -1, 1),
    y: clamp((clientY / safeHeight) * 2 - 1, -1, 1),
  };
}

export function tiltFromOrientation(beta: number | null, gamma: number | null): Tilt | null {
  if (beta == null || gamma == null || Number.isNaN(beta) || Number.isNaN(gamma)) {
    return null;
  }
  return {
    x: clamp(gamma / 28, -1, 1),
    y: clamp((beta - REST_BETA) / 28, -1, 1),
  };
}

export function needsOrientationPermission(): boolean {
  if (typeof DeviceOrientationEvent === "undefined") {
    return false;
  }
  const ctor = DeviceOrientationEvent as DeviceOrientationConstructor;
  return typeof ctor.requestPermission === "function";
}

export async function enableOrientation(): Promise<boolean> {
  if (typeof window === "undefined" || prefersReducedMotion()) {
    return false;
  }
  if (!needsOrientationPermission()) {
    return typeof window.DeviceOrientationEvent !== "undefined";
  }
  try {
    const ctor = DeviceOrientationEvent as DeviceOrientationConstructor;
    const result = await ctor.requestPermission?.();
    return result === "granted";
  } catch {
    return false;
  }
}

export function isStandaloneDisplay(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  const media = window.matchMedia?.("(display-mode: standalone)").matches;
  const iosStandalone = Boolean((navigator as Navigator & { standalone?: boolean }).standalone);
  return Boolean(media || iosStandalone);
}

export function isIosDevice(): boolean {
  if (typeof navigator === "undefined") {
    return false;
  }
  return /iphone|ipad|ipod/i.test(navigator.userAgent);
}
