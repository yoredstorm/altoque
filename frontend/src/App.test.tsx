import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

afterEach(() => {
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

  it("reads the clipboard and requests a download", async () => {
    const user = userEvent.setup();
    const readText = vi.fn().mockResolvedValue("https://vm.tiktok.com/ZMabcdef/");
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: { readText },
    });

    const blob = new Blob(["video"], { type: "video/mp4" });
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      headers: new Headers({
        "content-disposition": 'attachment; filename="clip.mp4"',
        "content-type": "video/mp4",
      }),
      blob: async () => blob,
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
    expect(await screen.findByText(/listo/i)).toBeInTheDocument();
  });

  it("shows a manual paste field when clipboard access fails", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: {
        readText: vi.fn().mockRejectedValue(new Error("denied")),
      },
    });

    render(<App />);
    await user.click(screen.getByRole("button", { name: /pegar y descargar/i }));

    expect(
      await screen.findByLabelText(/pega el enlace/i),
    ).toBeInTheDocument();
  });
});
