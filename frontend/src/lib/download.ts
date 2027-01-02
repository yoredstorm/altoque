import { Capacitor } from "@capacitor/core";
import { apiUrl } from "./api";
import { browserClientId } from "./clientId";
import { isNativeApp } from "./native";
import { validatePublicationUrl } from "./nativeUrl";
import { AltoqueDownloader } from "../plugins/altoqueDownloader";

export type ApiError = {
  error: string;
  message: string;
};

export type DownloadProgress = {
  message: string;
  percent: number | null;
  status?: string;
  itemsProcessed?: number;
  itemsTotal?: number;
  filesRecovered?: number;
  filesTotal?: number;
  missing?: number[];
  partial?: boolean;
  queuePosition?: number;
};

export type DownloadPart = {
  blob?: Blob;
  url?: string;
  filename: string;
  size: number;
  type: string;
  poster?: string;
};

export type DownloadOutcome = {
  blob?: Blob;
  filename: string;
  size: number;
  type: string;
  poster?: string;
  savedViaBrowser: boolean;
  savedToDevice?: boolean;
  parts?: DownloadPart[];
  count?: number;
  missing?: number[];
  partial?: boolean;
  filesRecovered?: number;
  filesTotal?: number;
};

type JobFileInfo = {
  index: number;
  filename: string;
  mediaType: string;
  size: number;
};

type JobReady = {
  size: number | null;
  filename?: string;
  mediaType?: string;
  posters?: Record<string, string>;
  files?: JobFileInfo[];
  missing?: number[];
  partial?: boolean;
  filesRecovered?: number;
  filesTotal?: number;
  message?: string;
};

type JobSnapshot = {
  status: string;
  message: string;
  percent: number | null;
  size?: number | null;
  filename?: string;
  mediaType?: string;
  posters?: Record<string, string>;
  files?: JobFileInfo[];
  itemsProcessed?: number;
  itemsTotal?: number;
  filesRecovered?: number;
  filesTotal?: number;
  missing?: number[];
  partial?: boolean;
  queuePosition?: number;
};

export type JobHandle = {
  id: string;
  token: string;
  requestId: string;
};

export type Mode = "auto" | "compact" | "audio" | "gif" | "frame" | "photos" | "ephemeral";
export type Options = {
  mode?: Mode;
  handoff?: boolean;
  retry?: number[];
  resume?: JobHandle;
  started?: (job: JobHandle) => void;
  preview?: boolean;
  onReady?: (parts: DownloadPart[]) => void;
};

const BLOB_LIMIT = 8 * 1024 * 1024;
const NATIVE_PREVIEW_LIMIT = 24 * 1024 * 1024;
const NATIVE_TOTAL_PREVIEW_LIMIT = 64 * 1024 * 1024;
const TERMINAL_OK = new Set(["READY", "done"]);
const TERMINAL_BAD = new Set(["FAILED", "CANCELLED", "EXPIRED", "error"]);

export function filenameFromDisposition(header: string | null): string {
  if (!header) {
    return "al-toque-media";
  }

  const utfMatch = header.match(/filename\*=UTF-8''([^;]+)/i);
  if (utfMatch?.[1]) {
    return decodeURIComponent(utfMatch[1]);
  }

  const match = header.match(/filename="?([^"]+)"?/i);
  return match?.[1] ?? "al-toque-media";
}

export async function requestDownload(url: string): Promise<DownloadOutcome> {
  return requestDownloadMany([url]);
}

export async function requestDownloadMany(
  urls: string[],
  onProgress?: (progress: DownloadProgress) => void,
  signal?: AbortSignal,
  options: Options = {},
): Promise<DownloadOutcome> {
  if (isNativeApp()) {
    return downloadNative(urls, onProgress, signal, options);
  }

  const requestId = createRequestId();
  let job: JobHandle | null = null;

  try {
    job = options.resume ?? (await createJob(urls, requestId, options, signal));
    options.started?.(job);
    const ready = await watchJob(job, onProgress, signal);
    options.onReady?.(describeReady(ready));
    signal?.throwIfAborted();
    if (document.hidden && import.meta.env.MODE !== "test") {
      await waitForForeground(signal);
    }
    return await fetchJobFile(job, signal, ready);
  } catch (error) {
    if (signal?.aborted) {
      if (job) {
        await cancelJob(job);
      }
      throw new Error("Descarga cancelada.");
    }
    if (job) {
      throw error instanceof Error ? error : new Error("No se pudo descargar.");
    }
    if (!options.retry && (!options.mode || options.mode === "auto") && isCompatibilityFailure(error)) {
      return downloadDirect(urls, onProgress, signal);
    }
    throw error instanceof Error ? error : new Error("No se pudo descargar.");
  }
}

async function downloadNative(
  urls: string[],
  onProgress?: (progress: DownloadProgress) => void,
  signal?: AbortSignal,
  options: Options = {},
): Promise<DownloadOutcome> {
  const rawUrl = urls[0] ?? "";
  let url: string;
  try {
    url = validatePublicationUrl(rawUrl);
  } catch (originalError) {
    try {
      const resolved = await AltoqueDownloader.resolveUrl({ url: rawUrl });
      url = validatePublicationUrl(resolved.url);
    } catch (resolveError) {
      throw resolveError instanceof Error ? resolveError : originalError;
    }
  }
  const progressHandle = await AltoqueDownloader.addListener("progress", (event) => {
    onProgress?.({
      message: event.message,
      percent: event.percent,
      status: "DOWNLOADING",
    });
  });
  const abort = () => {
    void AltoqueDownloader.cancel();
  };
  signal?.addEventListener("abort", abort);
  try {
    signal?.throwIfAborted();
    onProgress?.({ message: "Detectando publicación…", percent: 4, status: "ANALYZING" });
    const result = await AltoqueDownloader.download({
      url,
      mode: options.mode ?? "auto",
    });
    signal?.throwIfAborted();
    const parts: DownloadPart[] = [];
    let previewBytes = 0;
    for (const file of result.files) {
      const poster = safePoster(file.poster);
      let blob: Blob | undefined;
      if (
        file.size <= NATIVE_PREVIEW_LIMIT &&
        previewBytes + file.size <= NATIVE_TOTAL_PREVIEW_LIMIT
      ) {
        try {
          const response = await fetch(Capacitor.convertFileSrc(file.webPath || file.path), {
            signal,
          });
          if (response.ok) {
            blob = await response.blob();
            previewBytes += blob.size;
          }
        } catch (error) {
          if (signal?.aborted) throw error;
          // The file is already saved on the device; keep the poster if the preview fails.
        }
      }
      parts.push({
        blob,
        filename: file.filename,
        size: file.size,
        type: file.mimeType || blob?.type || "application/octet-stream",
        poster,
      });
    }
    if (!parts.length) {
      throw new Error("No se pudo descargar este enlace.");
    }
    const first = parts[0];
    if (parts.length === 1) {
      return {
        blob: first.blob,
        filename: first.filename,
        size: first.size,
        type: first.type,
        poster: first.poster,
        savedViaBrowser: false,
        savedToDevice: true,
      };
    }
    return {
      filename: `${parts.length} archivos`,
      size: parts.reduce((sum, part) => sum + part.size, 0),
      type: "application/octet-stream",
      savedViaBrowser: false,
      savedToDevice: true,
      parts,
      count: parts.length,
    };
  } catch (error) {
    if (signal?.aborted) {
      throw new Error("Descarga cancelada.");
    }
    throw error instanceof Error ? error : new Error("No se pudo descargar.");
  } finally {
    signal?.removeEventListener("abort", abort);
    await progressHandle.remove();
    await AltoqueDownloader.cleanup().catch(() => undefined);
  }
}

export async function cancelJob(job: JobHandle): Promise<void> {
  try {
    await fetch(apiUrl(`/api/jobs/${job.id}/cancel?token=${encodeURIComponent(job.token)}`), {
      method: "POST",
    });
  } catch {
    // Cancellation is best-effort if the network already dropped.
  }
}

async function createJob(
  urls: string[],
  requestId: string,
  options: Options,
  signal?: AbortSignal,
): Promise<JobHandle> {
  const created = await fetch(apiUrl(options.preview ? "/api/jobs?preview=true" : "/api/jobs"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": requestId,
      "X-AlToque-Client": browserClientId(),
    },
    body: JSON.stringify({
      ...(urls.length === 1 ? { url: urls[0] } : { urls }),
      request_id: requestId,
      browser_id: browserClientId(),
      mode: options.mode ?? "auto",
      retry_indices: options.retry,
      handoff: options.handoff,
    }),
    signal,
  });
  if (!created.ok) {
    throw new Error(await readError(created));
  }
  const payload = (await created.json()) as { id: string; token: string };
  return { id: payload.id, token: payload.token, requestId };
}

async function downloadDirect(
  urls: string[],
  onProgress?: (progress: DownloadProgress) => void,
  signal?: AbortSignal,
): Promise<DownloadOutcome> {
  onProgress?.({ message: "Descargando...", percent: null });
  const response = await fetch(apiUrl("/api/download"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(urls.length === 1 ? { url: urls[0] } : { urls }),
    signal,
  });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return toOutcome(response);
}

async function watchJob(
  job: JobHandle,
  onProgress?: (progress: DownloadProgress) => void,
  signal?: AbortSignal,
): Promise<JobReady> {
  let attempts = 0;
  while (attempts < 4) {
    try {
      return await readEventStream(job, onProgress, signal);
    } catch (error) {
      if (signal?.aborted) {
        throw error;
      }
      attempts += 1;
      const recovered = await recoverJob(job);
      if (recovered.status === "ready") {
        return recovered.ready ?? { size: recovered.size, files: recovered.files };
      }
      if (recovered.status === "failed") {
        throw error instanceof Error ? error : new Error("No se pudo descargar.");
      }
      if (attempts >= 4) {
        throw new Error("Se perdió el seguimiento de la descarga.");
      }
      await wait(300 * 2 ** attempts);
    }
  }
  return { size: null };
}

async function readEventStream(
  job: JobHandle,
  onProgress?: (progress: DownloadProgress) => void,
  signal?: AbortSignal,
): Promise<JobReady> {
  const response = await fetch(
    apiUrl(`/api/jobs/${job.id}/events?token=${encodeURIComponent(job.token)}`),
    { signal },
  );
  if (!response.ok || !response.body) {
    throw new Error("No se pudo seguir el progreso.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() ?? "";
    for (const chunk of chunks) {
      const line = chunk.split("\n").find((item) => item.startsWith("data: "));
      if (!line) continue;
      const payload = JSON.parse(line.slice(6)) as JobSnapshot;
      onProgress?.(progressFromSnapshot(payload));
      if (TERMINAL_BAD.has(payload.status)) {
        throw new Error(payload.message || "No se pudo descargar.");
      }
      if (TERMINAL_OK.has(payload.status)) {
        return readyFromSnapshot(payload);
      }
    }
  }

  const recovered = await recoverJob(job);
  if (recovered.status === "ready") {
    return recovered.ready ?? { size: recovered.size, files: recovered.files };
  }
  throw new Error("Se perdió el seguimiento de la descarga.");
}

async function recoverJob(job: JobHandle): Promise<{
  status: "ready" | "failed" | "active";
  size: number | null;
  files?: JobFileInfo[];
  ready?: JobReady;
}> {
  try {
    const response = await fetch(apiUrl(`/api/jobs/${job.id}?token=${encodeURIComponent(job.token)}`));
    if (!response.ok) {
      return { status: "failed", size: null };
    }
    const payload = (await response.json()) as JobSnapshot;
    if (TERMINAL_OK.has(payload.status)) {
      const ready = readyFromSnapshot(payload);
      return { status: "ready", size: ready.size, files: ready.files, ready };
    }
    if (TERMINAL_BAD.has(payload.status)) {
      throw new Error(payload.message || "No se pudo descargar.");
    }
    return { status: "active", size: null };
  } catch (error) {
    if (error instanceof Error && error.message !== "Failed to fetch") {
      throw error;
    }
    return { status: "active", size: null };
  }
}

async function fetchJobFile(
  job: JobHandle,
  signal?: AbortSignal,
  ready?: JobReady,
): Promise<DownloadOutcome> {
  const files = ready?.files;
  if (files && files.length > 1) {
    return withReadyMeta(await fetchJobParts(job, files, signal, ready?.posters), ready);
  }

  const fileUrl = apiUrl(`/api/jobs/${job.id}/file?token=${encodeURIComponent(job.token)}`);
  const knownSize = ready?.size ?? null;
  if (knownSize != null && knownSize > BLOB_LIMIT) {
    triggerUrlDownload(fileUrl);
    return withReadyMeta(
      {
        filename: ready?.filename || "al-toque-media",
        size: knownSize,
        type: ready?.mediaType || "application/octet-stream",
        poster: safePoster(ready?.posters?.["1"]),
        savedViaBrowser: true,
      },
      ready,
    );
  }

  const fileResponse = await fetch(fileUrl, { signal });
  if (!fileResponse.ok) {
    throw new Error(await readError(fileResponse));
  }
  return withReadyMeta(
    { ...(await toOutcome(fileResponse)), poster: safePoster(ready?.posters?.["1"]) },
    ready,
  );
}

async function fetchJobParts(
  job: JobHandle,
  files: JobFileInfo[],
  signal?: AbortSignal,
  posters?: Record<string, string>,
): Promise<DownloadOutcome> {
  const parts: DownloadPart[] = [];
  let totalSize = 0;
  let directCount = 0;
  for (const file of files) {
    const url = apiUrl(`/api/jobs/${job.id}/files/${file.index}?token=${encodeURIComponent(job.token)}`);
    const type = file.mediaType || "application/octet-stream";
    if (file.size > BLOB_LIMIT) {
      parts.push({
        url,
        filename: file.filename,
        size: file.size,
        type,
        poster: safePoster(posters?.[file.index]),
      });
      directCount += 1;
    } else {
      const response = await fetch(url, { signal });
      if (!response.ok) {
        throw new Error(await readError(response));
      }
      const blob = await response.blob();
      parts.push({
        blob,
        filename: file.filename,
        size: blob.size,
        type: blob.type || type,
        poster: safePoster(posters?.[file.index]),
      });
    }
    totalSize += parts[parts.length - 1].size;
  }
  return {
    filename: `${files.length} archivos`,
    size: totalSize,
    type: "application/octet-stream",
    savedViaBrowser: directCount > 0,
    parts,
    count: files.length,
  };
}

async function toOutcome(response: Response): Promise<DownloadOutcome> {
  const sizeHeader = response.headers.get("content-length") || response.headers.get("x-altoque-size");
  const size = sizeHeader ? Number(sizeHeader) : 0;
  const filename = filenameFromDisposition(response.headers.get("content-disposition"));
  const type = response.headers.get("content-type") || "application/octet-stream";

  if (size > BLOB_LIMIT) {
    const blob = await response.blob();
    return { blob, filename, size: blob.size, type, savedViaBrowser: false };
  }

  const blob = await response.blob();
  return {
    blob,
    filename,
    size: blob.size,
    type: blob.type || type,
    savedViaBrowser: false,
  };
}

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as ApiError;
    if (body.message) return body.message;
  } catch {
    // Keep the generic message when the API does not return JSON.
  }
  return "No pudimos descargar este enlace.";
}

function progressFromSnapshot(payload: JobSnapshot): DownloadProgress {
  return {
    message: payload.message,
    percent: payload.percent,
    status: payload.status,
    itemsProcessed: payload.itemsProcessed,
    itemsTotal: payload.itemsTotal,
    filesRecovered: payload.filesRecovered,
    filesTotal: payload.filesTotal,
    missing: payload.missing,
    partial: payload.partial,
    queuePosition: payload.queuePosition,
  };
}

function readyFromSnapshot(payload: JobSnapshot): JobReady {
  return {
    size: payload.size ?? null,
    filename: payload.filename,
    mediaType: payload.mediaType,
    posters: payload.posters,
    files: payload.files,
    missing: payload.missing,
    partial: payload.partial,
    filesRecovered: payload.filesRecovered,
    filesTotal: payload.filesTotal,
    message: payload.message,
  };
}

function withReadyMeta(outcome: DownloadOutcome, ready?: JobReady): DownloadOutcome {
  if (!ready) {
    return outcome;
  }
  return {
    ...outcome,
    missing: ready.missing,
    partial: ready.partial,
    filesRecovered: ready.filesRecovered,
    filesTotal: ready.filesTotal,
  };
}

function isCompatibilityFailure(error: unknown): boolean {
  return error instanceof TypeError;
}

function createRequestId(): string {
  if (crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

export function triggerBrowserDownload(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

export function triggerUrlDownload(url: string): void {
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.rel = "noopener";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
}

export function canShareFiles(blob: Blob, filename: string): boolean {
  if (!navigator.canShare || !navigator.share) {
    return false;
  }
  const file = new File([blob], filename, { type: blob.type || "application/octet-stream" });
  try {
    return navigator.canShare({ files: [file] });
  } catch {
    return false;
  }
}

export async function shareDownloadedFile(blob: Blob, filename: string): Promise<boolean> {
  if (!canShareFiles(blob, filename)) {
    return false;
  }
  const file = new File([blob], filename, { type: blob.type || "application/octet-stream" });
  await navigator.share({ files: [file], title: filename });
  return true;
}

function waitForForeground(signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    function finish() {
      if (document.hidden && !signal?.aborted) return;
      document.removeEventListener("visibilitychange", finish);
      signal?.removeEventListener("abort", finish);
      if (signal?.aborted) reject(signal.reason);
      else resolve();
    }
    document.addEventListener("visibilitychange", finish);
    signal?.addEventListener("abort", finish);
    finish();
  });
}

function safePoster(value?: string): string | undefined {
  return value && value.length <= 66_000 && /^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(value)
    ? value
    : undefined;
}

function describeReady(ready: JobReady): DownloadPart[] {
  if (ready.files?.length)
    return ready.files.map((file) => ({
      filename: file.filename,
      type: file.mediaType,
      size: file.size,
      poster: safePoster(ready.posters?.[file.index]),
    }));
  if (!ready.filename) return [];
  return [
    {
      filename: ready.filename,
      size: ready.size ?? 0,
      type: ready.mediaType ?? "application/octet-stream",
      poster: safePoster(ready.posters?.["1"]),
    },
  ];
}
