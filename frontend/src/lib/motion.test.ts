import { describe, expect, it } from "vitest";
import { isIosDevice, isMobileDevice, prefersReducedMotion } from "./motion";

describe("motion", () => {
  it("reports reduced motion from the media query", () => {
    expect(typeof prefersReducedMotion()).toBe("boolean");
  });

  it("detects iOS and mobile user agents", () => {
    expect(typeof isIosDevice()).toBe("boolean");
    expect(typeof isMobileDevice()).toBe("boolean");
  });

  it("treats a narrow viewport as a mobile device for instructions", () => {
    const original = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 390 });
    expect(isMobileDevice()).toBe(true);
    Object.defineProperty(window, "innerWidth", { configurable: true, value: original });
  });
});
