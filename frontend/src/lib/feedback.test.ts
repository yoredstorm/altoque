import { describe, expect, it } from "vitest";
import { detectPlatform, formatBytes, formatSuccessMessage } from "./feedback";

describe("detectPlatform", () => {
  it("names the network from the pasted url", () => {
    expect(detectPlatform("https://vm.tiktok.com/ZMabcdef/")).toBe("TikTok");
    expect(detectPlatform("https://www.instagram.com/reel/abc/")).toBe("Instagram");
    expect(detectPlatform("https://fb.watch/abc123/")).toBe("Facebook");
    expect(detectPlatform("https://x.com/user/status/1")).toBe("X");
    expect(detectPlatform("https://www.threads.net/@user/post/abc")).toBe("Threads");
  });

  it("labels YouTube videos and Shorts", () => {
    expect(detectPlatform("https://www.youtube.com/shorts/abc")).toBe("YouTube");
    expect(detectPlatform("https://youtu.be/abc")).toBe("YouTube");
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
