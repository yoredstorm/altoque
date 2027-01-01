import { describe, expect, it } from "vitest";
import { NativeUrlError, validatePublicationUrl } from "./nativeUrl";

describe("validatePublicationUrl", () => {
  it("accepts a public Instagram reel and strips tracking params", () => {
    expect(
      validatePublicationUrl("https://www.instagram.com/reel/AbCdEf123/?igsh=abc&utm_source=share"),
    ).toBe("https://www.instagram.com/reel/AbCdEf123");
  });

  it("rejects profile urls", () => {
    expect(() => validatePublicationUrl("https://www.instagram.com/nasa/")).toThrow(NativeUrlError);
  });

  it("accepts public YouTube videos and Shorts", () => {
    expect(validatePublicationUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=abc")).toBe(
      "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    );
    expect(validatePublicationUrl("https://youtu.be/dQw4w9WgXcQ")).toBe(
      "https://youtu.be/dQw4w9WgXcQ",
    );
    expect(validatePublicationUrl("https://www.youtube.com/shorts/abcdefghijk")).toBe(
      "https://www.youtube.com/shorts/abcdefghijk",
    );
    expect(validatePublicationUrl("https://m.youtube.com/watch?v=dQw4w9WgXcQ")).toBe(
      "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
    );
  });

  it("rejects a YouTube watch url without a video id", () => {
    expect(() => validatePublicationUrl("https://www.youtube.com/watch")).toThrow(NativeUrlError);
  });

  it("rejects a YouTube channel url", () => {
    expect(() => validatePublicationUrl("https://www.youtube.com/@nasa")).toThrow(NativeUrlError);
  });
});
