import { afterEach, describe, expect, it, vi } from "vitest";
import { vibrateError, vibrateSuccess } from "./haptics";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("haptics", () => {
  it("vibrates once on success when the API exists", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateSuccess();
    expect(vibrate).toHaveBeenCalledWith(40);
  });

  it("vibrates twice on error when the API exists", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateError();
    expect(vibrate).toHaveBeenCalledWith([30, 40, 30]);
  });

  it("does nothing when vibrate is unavailable", () => {
    vi.stubGlobal("navigator", { ...navigator, vibrate: undefined });
    expect(() => vibrateSuccess()).not.toThrow();
  });
});
