import { afterEach, describe, expect, it, vi } from "vitest";
import { apiUrl } from "./api";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("apiUrl", () => {
  it("keeps same-origin paths when VITE_API_URL is empty", () => {
    vi.stubEnv("VITE_API_URL", "");
    expect(apiUrl("/api/download")).toBe("/api/download");
  });

  it("prefixes the Render API url and strips a trailing slash", () => {
    vi.stubEnv("VITE_API_URL", "https://altoque-api.onrender.com/");
    expect(apiUrl("/api/download")).toBe("https://altoque-api.onrender.com/api/download");
  });
});
