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
  vi.resetModules();
  vi.doUnmock("./native");
  vi.doUnmock("@capacitor/haptics");
});

describe("native haptics", () => {
  it("uses the Capacitor plugin on a native app", async () => {
    vi.resetModules();
    vi.doMock("./native", () => ({ isNativeApp: () => true }));
    const impact = vi.fn(async () => undefined);
    vi.doMock("@capacitor/haptics", () => ({
      Haptics: { impact, vibrate: vi.fn(), notification: vi.fn() },
      ImpactStyle: { Light: "LIGHT" },
      NotificationType: { Success: "SUCCESS", Error: "ERROR" },
    }));
    const { vibrateTap } = await import("./haptics");
    vibrateTap();
    await Promise.resolve();
    expect(impact).toHaveBeenCalled();
  });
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
