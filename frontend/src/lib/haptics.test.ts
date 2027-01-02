import { afterEach, describe, expect, it, vi } from "vitest";
import {
  vibratePartial,
  vibrateError,
  vibrateProgress,
  vibrateStart,
  vibrateSuccess,
  vibrateTap,
} from "./haptics";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
  vi.doUnmock("./native");
  vi.doUnmock("../plugins/altoqueDownloader");
});

describe("native haptics", () => {
  it("uses the on-device signature patterns", async () => {
    vi.resetModules();
    vi.doMock("./native", () => ({ isNativeApp: () => true }));
    const haptic = vi.fn(async () => undefined);
    vi.doMock("../plugins/altoqueDownloader", () => ({
      AltoqueDownloader: { haptic },
    }));
    const { vibrateStart, vibrateProgress, vibrateSuccess, vibrateError, vibratePartial, vibrateTap } =
      await import("./haptics");
    vibrateStart();
    vibrateProgress();
    vibrateSuccess();
    vibrateError();
    vibratePartial();
    vibrateTap();
    await Promise.resolve();
    expect(haptic.mock.calls).toEqual([
      [{ pattern: "error" }],
      [{ pattern: "partial" }],
      [{ pattern: "tap" }],
    ]);
  });
});

describe("haptics", () => {
  it("vibrates the download start signature", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateStart();
    expect(vibrate).toHaveBeenCalledWith([22, 30, 22, 30, 22, 50, 120]);
  });

  it("vibrates a strong pattern on success", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateSuccess();
    expect(vibrate).toHaveBeenCalledWith([32, 40, 32, 40, 140]);
  });

  it("vibrates a heavy double pulse on error", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateError();
    expect(vibrate).toHaveBeenCalledWith([90, 55, 90, 55, 190]);
  });

  it("vibrates a crisp tap and a progress tick", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibrateTap();
    vibrateProgress();
    expect(vibrate).toHaveBeenNthCalledWith(1, [16]);
    expect(vibrate).toHaveBeenNthCalledWith(2, [26]);
  });

  it("vibrates a partial pulse", () => {
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    vibratePartial();
    expect(vibrate).toHaveBeenCalledWith([36, 36, 36, 36, 72]);
  });

  it("does nothing when vibrate is unavailable", () => {
    vi.stubGlobal("navigator", { ...navigator, vibrate: undefined });
    expect(() => vibrateSuccess()).not.toThrow();
  });
});
