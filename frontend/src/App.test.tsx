import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("App", () => {
  it("shows the paste and download button as the main action", () => {
    render(<App />);
    expect(
      screen.getByRole("button", { name: /pegar y descargar/i }),
    ).toBeInTheDocument();
  });

  it("shows the Al Toque logo", () => {
    render(<App />);
    expect(screen.getByRole("img", { name: /al toque/i })).toBeInTheDocument();
  });

  it("reads the clipboard and requests a download", async () => {
    const user = userEvent.setup();
    const readText = vi.fn().mockResolvedValue("https://vm.tiktok.com/ZMabcdef/");
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: { readText },
    });

    const blob = new Blob(["video"], { type: "video/mp4" });
    const fetchMock = vi.fn().mockImplementation(async (input: string) => {
      if (String(input).includes("/api/jobs") && !String(input).includes("/file") && !String(input).includes("/events")) {
        return {
          ok: false,
          json: async () => ({ message: "fallback" }),
        };
      }
      return {
        ok: true,
        headers: new Headers({
          "content-disposition": 'attachment; filename="clip.mp4"',
          "content-type": "video/mp4",
        }),
        blob: async () => blob,
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    const createObjectURL = vi.fn().mockReturnValue("blob:clip");
    const revokeObjectURL = vi.fn();
    vi.spyOn(URL, "createObjectURL").mockImplementation(createObjectURL);
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(revokeObjectURL);

    render(<App />);
    await user.click(screen.getByRole("button", { name: /pegar y descargar/i }));

    expect(readText).toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/download",
      expect.objectContaining({
        method: "POST",
      }),
    );
    expect(
      await screen.findByText(/TikTok · clip\.mp4 ·/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /listo/i })).toBeInTheDocument();
  });

  it("returns the button to idle after a successful download", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: {
        readText: vi.fn().mockResolvedValue("https://www.instagram.com/reel/abc/"),
      },
    });

    const blob = new Blob(["video-bytes"], { type: "video/mp4" });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: string) => {
        if (String(input).includes("/api/jobs") && !String(input).includes("/file")) {
          return { ok: false, json: async () => ({ message: "fallback" }) };
        }
        return {
          ok: true,
          headers: new Headers({
            "content-disposition": 'attachment; filename="reel.mp4"',
            "content-type": "video/mp4",
          }),
          blob: async () => blob,
        };
      }),
    );
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:reel");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);

    render(<App />);
    await user.click(screen.getByRole("button", { name: /pegar y descargar/i }));
    expect(await screen.findByText(/Instagram · reel\.mp4/i)).toBeInTheDocument();

    expect(
      await screen.findByRole(
        "button",
        { name: /pegar y descargar/i },
        { timeout: 3000 },
      ),
    ).toBeInTheDocument();
  });

  it("does not show a manual paste field when clipboard access fails", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: {
        readText: vi.fn().mockRejectedValue(new Error("denied")),
      },
    });

    render(<App />);
    await user.click(screen.getByRole("button", { name: /pegar y descargar/i }));

    expect(screen.queryByLabelText(/pega el enlace/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(
      await screen.findByText(/no pude leer el portapapeles/i),
    ).toBeInTheDocument();
  });

  it("never renders a manual paste input on the main screen", () => {
    render(<App />);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/pega el enlace/i)).not.toBeInTheDocument();
  });
});
