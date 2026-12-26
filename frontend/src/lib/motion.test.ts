import { describe, expect, it } from "vitest";
import { clamp, tiltFromOrientation, tiltFromPointer } from "./motion";

describe("motion", () => {
  it("clamps values into range", () => {
    expect(clamp(4, -1, 1)).toBe(1);
    expect(clamp(-3, -1, 1)).toBe(-1);
    expect(clamp(0.2, -1, 1)).toBe(0.2);
  });

  it("maps pointer position to a centered tilt", () => {
    expect(tiltFromPointer(0, 0, 100, 200)).toEqual({ x: -1, y: -1 });
    expect(tiltFromPointer(50, 100, 100, 200)).toEqual({ x: 0, y: 0 });
    expect(tiltFromPointer(100, 200, 100, 200)).toEqual({ x: 1, y: 1 });
  });

  it("maps phone orientation around a natural holding angle", () => {
    expect(tiltFromOrientation(null, 10)).toBeNull();
    expect(tiltFromOrientation(52, 0)).toEqual({ x: 0, y: 0 });
    expect(tiltFromOrientation(80, 28)).toEqual({ x: 1, y: 1 });
  });
});
