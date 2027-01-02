import { describe, expect, it } from "vitest";
import { extractUrlFromText } from "./extractUrl";

describe("extractUrlFromText", () => {
  it("returns a bare https url", () => {
    expect(extractUrlFromText("https://vm.tiktok.com/ZMabcdef/")).toBe(
      "https://vm.tiktok.com/ZMabcdef/",
    );
  });

  it("extracts the first https url from share text", () => {
    expect(
      extractUrlFromText("Mira esto https://www.instagram.com/reel/AbCdEf123/ 🔥"),
    ).toBe("https://www.instagram.com/reel/AbCdEf123/");
  });

  it("returns null when there is no https url", () => {
    expect(extractUrlFromText("sin enlace")).toBeNull();
  });

  it("unwraps known redirect wrappers before downloading", async () => {
    const { extractUrlsFromText } = await import("./extractUrl");
    expect(
      extractUrlsFromText(
        "Mira https://l.instagram.com/?u=https%3A%2F%2Fwww.instagram.com%2Freel%2FAbCdEf123%2F&e=abc",
      ),
    ).toEqual(["https://www.instagram.com/reel/AbCdEf123/"]);
  });

  it("extracts every https url from mixed text", async () => {
    const { extractUrlsFromText } = await import("./extractUrl");
    expect(
      extractUrlsFromText(
        "uno https://vm.tiktok.com/ZMabcdef/ dos https://www.instagram.com/reel/AbCdEf123/",
      ),
    ).toEqual([
      "https://vm.tiktok.com/ZMabcdef/",
      "https://www.instagram.com/reel/AbCdEf123/",
    ]);
  });
});
