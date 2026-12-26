import { afterEach, describe, expect, it, vi } from "vitest";
import {
  vibratePartial,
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

  it("vibrates once on error when the API exists", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateError();
    expect(vibrate).toHaveBeenCalledWith(65);
  });

  it("vibrates a short tap and a progress tick", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateTap();
    vibrateProgress();
    expect(vibrate).toHaveBeenNthCalledWith(1, 12);
    expect(vibrate).toHaveBeenNthCalledWith(2, 10);
  });

  it("vibrates a partial pulse", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibratePartial();
    expect(vibrate).toHaveBeenCalledWith(32);
  });

  it("does nothing when vibrate is unavailable", () => {
    vi.stubGlobal("navigator", { ...navigator, vibrate: undefined });
    expect(() => vibrateSuccess()).not.toThrow();
  });
});
