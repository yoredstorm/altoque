import { afterEach, expect, it, vi } from "vitest";
import { pocket, remember, duplicate } from "./pocket";

afterEach(() => {
  vi.useRealTimers();
  localStorage.clear();
});

it("forgets recent links and distinguishes audio from video", () => {
  vi.useFakeTimers();
  remember("example", "audio");
  expect(duplicate("example", "audio")).toBe(true);
  expect(duplicate("example", "auto")).toBe(false);
  vi.advanceTimersByTime(180001);
  expect(duplicate("example", "audio")).toBe(false);
});

it("expires unfinished jobs and removes their token on the next read", () => {
  vi.useFakeTimers();
  const job = { id: "job", token: "token", requestId: "test" };
  pocket(job);
  expect(pocket()).toEqual(job);
  vi.advanceTimersByTime(600001);
  expect(pocket()).toBeNull();
  expect(localStorage.length).toBe(0);
});
