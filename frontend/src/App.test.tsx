import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

vi.mock("./lib/native", () => ({
  isNativeApp: () => false,
}));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function mockJobDownload(filename: string, bytes = "video") {
  const blob = new Blob([bytes], { type: "video/mp4" });
  const encoder = new TextEncoder();
  return vi.fn().mockImplementation(async (input: string) => {
    const url = String(input);
    if (
      url.includes("/api/jobs") &&
      !url.includes("/file") &&
      !url.includes("/events") &&
      !url.includes("/cancel")
    ) {
      return {
        ok: true,
        json: async () => ({ id: "job1", token: "tok1" }),
      };
    }
    if (url.includes("/events")) {
      return {
        ok: true,
        body: {
          getReader() {
            let sent = false;
            return {
              async read() {
                if (sent) return { done: true, value: undefined };
                sent = true;
                return {
                  done: false,
                  value: encoder.encode(
                    'data: {"status":"DOWNLOADING","message":"Descargando...","percent":40}\n\ndata: {"status":"READY","message":"Archivo listo.","percent":100}\n\n',
                  ),
                };
              },
            };
          },
        },
      };
    }
    return {
      ok: true,
      headers: new Headers({
        "content-disposition": `attachment; filename="${filename}"`,
        "content-type": "video/mp4",
        "content-length": String(bytes.length),
      }),
      blob: async () => blob,
      body: { cancel: async () => undefined },
    };
  });
}

describe("App", () => {
  it("shows the paste and download button as the main action", () => {
    render(<App />);
    expect(screen.getByRole("button", { name: /pegar y descargar/i })).toBeInTheDocument();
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

    const fetchMock = mockJobDownload("clip.mp4");
    vi.stubGlobal("fetch", fetchMock);

    const createObjectURL = vi.fn().mockReturnValue("blob:clip");
    const revokeObjectURL = vi.fn();
    vi.spyOn(URL, "createObjectURL").mockImplementation(createObjectURL);
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(revokeObjectURL);

    render(<App />);
    await user.click(screen.getByRole("button", { name: /pegar y descargar/i }));

    expect(readText).toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/jobs?preview=true",
      expect.objectContaining({
        method: "POST",
      }),
    );
    expect(await screen.findByText(/TikTok · clip\.mp4 ·/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /archivo listo/i })).toBeInTheDocument();
  });

  it("returns the button to idle after a successful download", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: {
        readText: vi.fn().mockResolvedValue("https://www.instagram.com/reel/abc/"),
      },
    });

    vi.stubGlobal("fetch", mockJobDownload("reel.mp4", "video-bytes"));
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:reel");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);

    render(<App />);
    await user.click(screen.getByRole("button", { name: /pegar y descargar/i }));
    expect(await screen.findByText(/Instagram · reel\.mp4/i)).toBeInTheDocument();

    expect(
      await screen.findByRole("button", { name: /pegar y descargar/i }, { timeout: 4500 }),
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
    expect(await screen.findByText(/no pude leer el portapapeles/i)).toBeInTheDocument();
  });

  it("never renders a manual paste input on the main screen", () => {
    render(<App />);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/pega el enlace/i)).not.toBeInTheDocument();
  });

  it("reveals the supported networks from the footer", async () => {
    const user = userEvent.setup();
    render(<App />);
    expect(screen.queryByText(/pinterest, reddit, vimeo y bluesky/i)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /redes soportadas/i }));
    expect(screen.getByText(/pinterest, reddit, vimeo y bluesky/i)).toBeInTheDocument();
    expect(screen.queryByText(/shorts/i)).not.toBeInTheDocument();
  });

  it("shows a cancel action while a download is running", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("navigator", {
      ...navigator,
      clipboard: {
        readText: vi.fn().mockResolvedValue("https://vm.tiktok.com/ZMabcdef/"),
      },
    });

    let releaseEvents: (() => void) | undefined;
    const encoder = new TextEncoder();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: string, init?: RequestInit) => {
        const url = String(input);
        if (init?.signal?.aborted) {
          throw new DOMException("Aborted", "AbortError");
        }
        if (
          url.includes("/api/jobs") &&
          !url.includes("/file") &&
          !url.includes("/events") &&
          !url.includes("/cancel")
        ) {
          return { ok: true, json: async () => ({ id: "job1", token: "tok1" }) };
        }
        if (url.includes("/cancel")) {
          return { ok: true, json: async () => ({ status: "CANCELLED" }) };
        }
        if (url.includes("/events")) {
          return {
            ok: true,
            body: {
              getReader() {
                return {
                  read() {
                    return new Promise((resolve, reject) => {
                      init?.signal?.addEventListener("abort", () => {
                        reject(new DOMException("Aborted", "AbortError"));
                      });
                      releaseEvents = () =>
                        resolve({
                          done: false,
                          value: encoder.encode(
                            'data: {"status":"DOWNLOADING","message":"Descargando...","percent":40}\n\n',
                          ),
                        });
                    });
                  },
                };
              },
            },
          };
        }
        throw new Error(`unexpected fetch ${url}`);
      }),
    );

    render(<App />);
    await user.click(screen.getByRole("button", { name: /pegar y descargar/i }));
    expect(await screen.findByRole("button", { name: /cancelar/i })).toBeInTheDocument();
    releaseEvents?.();
    expect(await screen.findByRole("button", { name: /descargando · 40%/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /cancelar/i }));
    expect(await screen.findByRole("button", { name: /descarga cancelada/i })).toBeInTheDocument();
  });

  it("waits for the connection when the device is offline and resumes automatically", async () => {
    const user = userEvent.setup();
    const nav = {
      ...navigator,
      onLine: false,
      clipboard: {
        readText: vi.fn().mockResolvedValue("https://www.instagram.com/reel/offline/"),
      },
    };
    vi.stubGlobal("navigator", nav);
    const fetchMock = mockJobDownload("offline.mp4");
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:offline");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);

    render(<App />);
    await user.click(screen.getByRole("button", { name: /pegar y descargar/i }));
    expect(await screen.findByText(/sin conexión\. se descargará al volver la señal/i)).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    nav.onLine = true;
    window.dispatchEvent(new Event("online"));
    expect(await screen.findByText(/Instagram · offline\.mp4/i)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalled();
  });

  it("starts a download when the PWA opens from a shared link", async () => {
    window.history.replaceState({}, "", "/?url=https://vm.tiktok.com/ZMabcdef/");
    const fetchMock = mockJobDownload("clip.mp4");
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:clip");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);

    render(<App />);

    expect(await screen.findByText(/TikTok · clip\.mp4 ·/i)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/jobs?preview=true",
      expect.objectContaining({
        method: "POST",
      }),
    );
    window.history.replaceState({}, "", "/");
  });
});
