import { describe, expect, it } from "vitest";
import { detectPlatform, formatBytes, formatSuccessMessage, platformTint } from "./feedback";

describe("detectPlatform", () => {
  it("names the network from the pasted url", () => {
    expect(detectPlatform("https://vm.tiktok.com/ZMabcdef/")).toBe("TikTok");
    expect(detectPlatform("https://www.instagram.com/reel/abc/")).toBe("Instagram");
    expect(detectPlatform("https://fb.watch/abc123/")).toBe("Facebook");
    expect(detectPlatform("https://x.com/user/status/1")).toBe("X");
    expect(detectPlatform("https://www.threads.net/@user/post/abc")).toBe("Threads");
  });

  it("does not label YouTube as an available platform", () => {
    expect(detectPlatform("https://www.youtube.com/shorts/abc")).toBe("Enlace");
    expect(detectPlatform("https://youtu.be/abc")).toBe("Enlace");
  });
});

describe("platformTint", () => {
  it("returns a brand-adjacent tint for known networks", () => {
    expect(platformTint("TikTok")).toBe(0x25f4ee);
    expect(platformTint("Instagram")).toBe(0xe1306c);
    expect(platformTint("Enlace")).toBe(0xff3d6e);
  });
});

describe("formatBytes", () => {
  it("formats megabytes with one decimal", () => {
    expect(formatBytes(5.5 * 1024 * 1024)).toBe("5.5 MB");
  });

  it("formats small files in kilobytes", () => {
    expect(formatBytes(2048)).toBe("2 KB");
  });
});

describe("formatSuccessMessage", () => {
  it("joins platform, filename and size in one line", () => {
    expect(
      formatSuccessMessage({
        platform: "Instagram",
        filename: "Video_by_nasa.mp4",
        size: 5.5 * 1024 * 1024,
      }),
    ).toBe("Instagram · Video_by_nasa.mp4 · 5.5 MB");
  });
});
