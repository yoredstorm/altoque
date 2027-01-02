import { afterEach, describe, expect, it, vi } from "vitest";
import { requestDownloadMany } from "./download";

vi.mock("./native", () => ({
  isNativeApp: () => false,
}));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function sseResponse(events: unknown[]) {
  const encoder = new TextEncoder();
  const payload = events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("");
  return {
    ok: true,
    body: {
      getReader() {
        let sent = false;
        return {
          async read() {
            if (sent) return { done: true, value: undefined };
            sent = true;
            return { done: false, value: encoder.encode(payload) };
          },
        };
      },
    },
  };
}

describe("requestDownloadMany native", () => {
  it("uses the on-device plugin, cleans temp files and never calls the remote API", async () => {
    vi.resetModules();
    vi.doMock("./native", () => ({ isNativeApp: () => true }));
    vi.doMock("./nativeUrl", () => ({
      validatePublicationUrl: (url: string) => url,
    }));
    const download = vi.fn(async () => ({
      files: [
        {
          path: "/tmp/clip.mp4",
          webPath: "/tmp/clip.mp4",
          filename: "clip.mp4",
          mimeType: "video/mp4",
          size: 4,
        },
      ],
    }));
    const cleanup = vi.fn(async () => undefined);
    vi.doMock("../plugins/altoqueDownloader", () => ({
      AltoqueDownloader: {
        download,
        cancel: vi.fn(),
        cleanup,
        addListener: vi.fn(async () => ({ remove: vi.fn() })),
      },
    }));
    const fetchMock = vi.fn(async () => ({
      ok: true,
      blob: async () => new Blob(["data"], { type: "video/mp4" }),
    }));
    vi.stubGlobal("fetch", fetchMock);
    const { requestDownloadMany: nativeDownload } = await import("./download");
    const result = await nativeDownload(["https://www.instagram.com/reel/AbCdEf123/"]);
    expect(download).toHaveBeenCalled();
    expect(result.savedToDevice).toBe(true);
    expect(result.filename).toBe("clip.mp4");
    expect(cleanup).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls.every((call) => !String(call[0]).includes("/api/"))).toBe(true);
  });

  it("resolves wrapped links through the native resolver before downloading", async () => {
    vi.resetModules();
    vi.doMock("./native", () => ({ isNativeApp: () => true }));
    vi.doMock("./nativeUrl", () => ({
      validatePublicationUrl: (url: string) => {
        if (url.includes("t.co")) throw new Error("wrapped");
        return url;
      },
    }));
    const resolveUrl = vi.fn(async () => ({
      url: "https://www.instagram.com/reel/AbCdEf123/",
    }));
    const download = vi.fn(async () => ({
      files: [
        {
          path: "/tmp/clip.mp4",
          webPath: "/tmp/clip.mp4",
          filename: "clip.mp4",
          mimeType: "video/mp4",
          size: 4,
        },
      ],
    }));
    const cleanup = vi.fn(async () => undefined);
    vi.doMock("../plugins/altoqueDownloader", () => ({
      AltoqueDownloader: {
        download,
        cancel: vi.fn(),
        cleanup,
        resolveUrl,
        addListener: vi.fn(async () => ({ remove: vi.fn() })),
      },
    }));
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        blob: async () => new Blob(["data"], { type: "video/mp4" }),
      })),
    );
    const { requestDownloadMany: nativeDownload } = await import("./download");
    const result = await nativeDownload(["https://t.co/abc"]);
    expect(resolveUrl).toHaveBeenCalledWith({ url: "https://t.co/abc" });
    expect(download).toHaveBeenCalledWith(
      expect.objectContaining({ url: "https://www.instagram.com/reel/AbCdEf123/" }),
    );
    expect(result.savedToDevice).toBe(true);
  });

  it("skips large previews and keeps the native poster for big videos", async () => {
    vi.resetModules();
    vi.doMock("./native", () => ({ isNativeApp: () => true }));
    vi.doMock("./nativeUrl", () => ({
      validatePublicationUrl: (url: string) => url,
    }));
    const poster = `data:image/jpeg;base64,${"YQ=="}`;
    const download = vi.fn(async () => ({
      files: [
        {
          path: "/tmp/big.mp4",
          webPath: "/tmp/big.mp4",
          filename: "big.mp4",
          mimeType: "video/mp4",
          size: 200 * 1024 * 1024,
          poster,
        },
      ],
    }));
    const cleanup = vi.fn(async () => undefined);
    vi.doMock("../plugins/altoqueDownloader", () => ({
      AltoqueDownloader: {
        download,
        cancel: vi.fn(),
        cleanup,
        addListener: vi.fn(async () => ({ remove: vi.fn() })),
      },
    }));
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const { requestDownloadMany: nativeDownload } = await import("./download");
    const result = await nativeDownload(["https://www.instagram.com/reel/AbCdEf123/"]);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(result.blob).toBeUndefined();
    expect(result.poster).toBe(poster);
    expect(result.savedToDevice).toBe(true);
    expect(cleanup).toHaveBeenCalledTimes(1);
  });

  it("cleans temp files when the native download fails", async () => {
    vi.resetModules();
    vi.doMock("./native", () => ({ isNativeApp: () => true }));
    vi.doMock("./nativeUrl", () => ({
      validatePublicationUrl: (url: string) => url,
    }));
    const cleanup = vi.fn(async () => undefined);
    vi.doMock("../plugins/altoqueDownloader", () => ({
      AltoqueDownloader: {
        download: vi.fn(async () => {
          throw new Error("La plataforma bloqueó la descarga.");
        }),
        cancel: vi.fn(),
        cleanup,
        addListener: vi.fn(async () => ({ remove: vi.fn() })),
      },
    }));
    const { requestDownloadMany: nativeDownload } = await import("./download");
    await expect(nativeDownload(["https://www.instagram.com/reel/AbCdEf123/"])).rejects.toThrow(
      "La plataforma bloqueó la descarga.",
    );
    expect(cleanup).toHaveBeenCalledTimes(1);
  });
});

describe("requestDownloadMany carousel", () => {
  it("returns every carousel image as a separate part", async () => {
    const calls: string[] = [];
    const fetchMock = vi.fn(async (input: string) => {
      const url = String(input);
      calls.push(url);
      if (url === "/api/jobs") {
        return { ok: true, json: async () => ({ id: "job1", token: "tok1" }) };
      }
      if (url.includes("/events")) {
        return sseResponse([
          { status: "DOWNLOADING", message: "Descargando...", percent: 50 },
          {
            status: "READY",
            message: "Archivos listos.",
            percent: 100,
            files: [
              { index: 1, filename: "foto-1.jpg", mediaType: "image/jpeg", size: 3 },
              { index: 2, filename: "foto-2.jpg", mediaType: "image/jpeg", size: 3 },
            ],
          },
        ]);
      }
      if (url.includes("/files/1")) {
        return {
          ok: true,
          headers: new Headers({ "content-type": "image/jpeg" }),
          blob: async () => new Blob(["uno"], { type: "image/jpeg" }),
        };
      }
      if (url.includes("/files/2")) {
        return {
          ok: true,
          headers: new Headers({ "content-type": "image/jpeg" }),
          blob: async () => new Blob(["dos"], { type: "image/jpeg" }),
        };
      }
      throw new Error(`unexpected fetch ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    const outcome = await requestDownloadMany(["https://www.instagram.com/p/AbCdEf123/"]);

    expect(outcome.count).toBe(2);
    expect(outcome.parts?.map((part) => part.filename)).toEqual(["foto-1.jpg", "foto-2.jpg"]);
    expect(outcome.parts?.every((part) => part.blob instanceof Blob)).toBe(true);
    expect(calls.some((url) => url.includes("/files/1?token=tok1"))).toBe(true);
    expect(calls.some((url) => url.includes("/files/2?token=tok1"))).toBe(true);
  });

  it("recovers the carousel file list from the recovered job status", async () => {
    const fetchMock = vi.fn(async (input: string) => {
      const url = String(input);
      if (url === "/api/jobs") {
        return { ok: true, json: async () => ({ id: "job2", token: "tok2" }) };
      }
      if (url.includes("/events")) {
        return { ok: false, body: null };
      }
      if (url.includes("/api/jobs/job2?")) {
        return {
          ok: true,
          json: async () => ({
            status: "READY",
            size: 6,
            files: [
              { index: 1, filename: "a.jpg", mediaType: "image/jpeg", size: 3 },
              { index: 2, filename: "b.jpg", mediaType: "image/jpeg", size: 3 },
            ],
          }),
        };
      }
      if (url.includes("/files/")) {
        return {
          ok: true,
          headers: new Headers({ "content-type": "image/jpeg" }),
          blob: async () => new Blob(["abc"], { type: "image/jpeg" }),
        };
      }
      throw new Error(`unexpected fetch ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    const outcome = await requestDownloadMany(["https://www.instagram.com/p/AbCdEf123/"]);

    expect(outcome.parts?.map((part) => part.filename)).toEqual(["a.jpg", "b.jpg"]);
    expect(outcome.count).toBe(2);
  });

  it("forwards job status and real percent to the progress callback", async () => {
    const progress: Array<{ status?: string; percent: number | null }> = [];
    const fetchMock = vi.fn(async (input: string) => {
      const url = String(input);
      if (url === "/api/jobs") {
        return { ok: true, json: async () => ({ id: "job3", token: "tok3" }) };
      }
      if (url.includes("/events")) {
        return sseResponse([
          { status: "ANALYZING", message: "Detectando contenido...", percent: 4 },
          { status: "DOWNLOADING", message: "Descargando...", percent: 40 },
          { status: "READY", message: "Archivo listo.", percent: 100, size: 5 },
        ]);
      }
      if (url.includes("/file")) {
        return {
          ok: true,
          headers: new Headers({
            "content-disposition": 'attachment; filename="clip.mp4"',
            "content-type": "video/mp4",
            "content-length": "5",
          }),
          blob: async () => new Blob(["video"], { type: "video/mp4" }),
        };
      }
      throw new Error(`unexpected fetch ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    await requestDownloadMany(["https://vm.tiktok.com/ZMabcdef/"], (event) => {
      progress.push({ status: event.status, percent: event.percent });
    });

    expect(progress).toEqual([
      { status: "ANALYZING", percent: 4 },
      { status: "DOWNLOADING", percent: 40 },
      { status: "READY", percent: 100 },
    ]);
  });
});

it("resumes a partial job without submitting another download", async () => {
  const fetchMock = vi.fn(async (path: string) => {
    if (path.includes("/events"))
      return sseResponse([
        { status: "READY", partial: true, missing: [2], filesTotal: 2, filesRecovered: 1 },
      ]);
    if (path.includes("/file")) return new Response("image");
    throw new Error("unexpected job");
  });
  vi.stubGlobal("fetch", fetchMock);
  const file = await requestDownloadMany([], undefined, undefined, {
    resume: { id: "abc", token: "secret", requestId: "existing" },
  });
  expect(file.missing).toEqual([2]);
  expect(file.partial).toBe(true);
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it("shows the small poster before handing a large file to the browser", async () => {
  const ready = vi.fn();
  const poster = "data:image/jpeg;base64,YQ==";
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const fetchMock = vi.fn(async (url: string) => {
    if (url === "/api/jobs?preview=true")
      return { ok: true, json: async () => ({ id: "job", token: "token" }) };
    if (url.includes("/events"))
      return sseResponse([
        {
          status: "READY",
          size: 20_000_000,
          filename: "clip.mp4",
          mediaType: "video/mp4",
          posters: { "1": poster },
        },
      ]);
    throw new Error("Must not fetch a large blob");
  });
  vi.stubGlobal("fetch", fetchMock);
  const result = await requestDownloadMany(
    ["https://www.instagram.com/reel/example/"],
    undefined,
    undefined,
    { preview: true, onReady: ready },
  );
  expect(ready).toHaveBeenCalledWith([
    { filename: "clip.mp4", type: "video/mp4", size: 20_000_000, poster },
  ]);
  expect(result.poster).toBe(poster);
  expect(result.blob).toBeUndefined();
  expect(result.savedViaBrowser).toBe(true);
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
