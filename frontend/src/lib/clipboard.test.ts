import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
  vi.doUnmock("./native");
  vi.doUnmock("@capacitor/clipboard");
});

describe("readClipboardText", () => {
  it("reads the browser clipboard on the web", async () => {
    vi.doMock("./native", () => ({ isNativeApp: () => false }));
    const readText = vi.fn().mockResolvedValue("https://www.instagram.com/reel/abc/");
    vi.stubGlobal("navigator", { clipboard: { readText } });
    const { readClipboardText } = await import("./clipboard");
    await expect(readClipboardText()).resolves.toBe("https://www.instagram.com/reel/abc/");
    expect(readText).toHaveBeenCalled();
  });

  it("reads the native clipboard plugin inside the APK", async () => {
    vi.doMock("./native", () => ({ isNativeApp: () => true }));
    const read = vi.fn().mockResolvedValue({ value: "https://vm.tiktok.com/ZMabcdef/", type: "text/plain" });
    vi.doMock("@capacitor/clipboard", () => ({ Clipboard: { read } }));
    const { readClipboardText } = await import("./clipboard");
    await expect(readClipboardText()).resolves.toBe("https://vm.tiktok.com/ZMabcdef/");
    expect(read).toHaveBeenCalled();
  });
});
