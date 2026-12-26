import { afterEach, describe, expect, it, vi } from "vitest";
import {
  vibrateCancel,
  vibrateError,
  vibrateProgress,
  vibrateSuccess,
  vibrateTap,
} from "./haptics";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("haptics", () => {
  it("vibrates a double pulse on success when the API exists", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateSuccess();
    expect(vibrate).toHaveBeenCalledWith([22, 36, 28]);
  });

  it("vibrates twice on error when the API exists", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateError();
    expect(vibrate).toHaveBeenCalledWith([30, 40, 30]);
  });

  it("vibrates a short tap and a progress tick", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateTap();
    vibrateProgress();
    expect(vibrate).toHaveBeenNthCalledWith(1, 12);
    expect(vibrate).toHaveBeenNthCalledWith(2, 10);
  });

  it("vibrates a cancel pattern", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateCancel();
    expect(vibrate).toHaveBeenCalledWith([16, 28, 16]);
  });

  it("does nothing when vibrate is unavailable", () => {
    vi.stubGlobal("navigator", { ...navigator, vibrate: undefined });
    expect(() => vibrateSuccess()).not.toThrow();
  });
});
