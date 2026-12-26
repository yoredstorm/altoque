import { apiUrl } from "./api";

export type ApiError = {
  error: string;
  message: string;
};

export type DownloadProgress = {
  message: string;
  percent: number | null;
};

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

export async function requestDownload(
  url: string,
): Promise<{ blob: Blob; filename: string; size: number; type: string }> {
  return requestDownloadMany([url]);
}

export async function requestDownloadMany(
  urls: string[],
  onProgress?: (progress: DownloadProgress) => void,
): Promise<{ blob: Blob; filename: string; size: number; type: string }> {
  try {
    return await downloadWithJob(urls, onProgress);
  } catch {
    return downloadDirect(urls, onProgress);
  }
}

async function downloadWithJob(
  urls: string[],
  onProgress?: (progress: DownloadProgress) => void,
): Promise<{ blob: Blob; filename: string; size: number; type: string }> {
  const created = await fetch(apiUrl("/api/jobs"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(urls.length === 1 ? { url: urls[0] } : { urls }),
  });
  if (!created.ok) {
    throw new Error(await readError(created));
  }
  const job = (await created.json()) as { id: string; token: string };
  await watchJob(job.id, onProgress);
  const fileResponse = await fetch(
    apiUrl(`/api/jobs/${job.id}/file?token=${encodeURIComponent(job.token)}`),
  );
  if (!fileResponse.ok) {
    throw new Error(await readError(fileResponse));
  }
  return toFile(fileResponse);
}

async function downloadDirect(
  urls: string[],
  onProgress?: (progress: DownloadProgress) => void,
): Promise<{ blob: Blob; filename: string; size: number; type: string }> {
  onProgress?.({ message: "Descargando...", percent: null });
  const response = await fetch(apiUrl("/api/download"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(urls.length === 1 ? { url: urls[0] } : { urls }),
  });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return toFile(response);
}

async function watchJob(
  jobId: string,
  onProgress?: (progress: DownloadProgress) => void,
): Promise<void> {
  const response = await fetch(apiUrl(`/api/jobs/${jobId}/events`));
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
      const payload = JSON.parse(line.slice(6)) as {
        status: string;
        message: string;
        percent: number | null;
      };
      onProgress?.({ message: payload.message, percent: payload.percent });
      if (payload.status === "error") {
        throw new Error(payload.message || "No se pudo descargar.");
      }
      if (payload.status === "done") {
        return;
      }
    }
  }
}

async function toFile(response: Response) {
  const blob = await response.blob();
  return {
    blob,
    filename: filenameFromDisposition(response.headers.get("content-disposition")),
    size: blob.size,
    type: blob.type || response.headers.get("content-type") || "application/octet-stream",
  };
}

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as ApiError;
    if (body.message) return body.message;
  } catch {
    // Keep the generic message when the API does not return JSON.
  }
  return "No se pudo descargar este enlace.";
}

export function triggerBrowserDownload(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
}

export async function shareDownloadedFile(blob: Blob, filename: string): Promise<boolean> {
  const file = new File([blob], filename, { type: blob.type || "application/octet-stream" });
  if (!navigator.canShare?.({ files: [file] })) {
    return false;
  }
  await navigator.share({ files: [file], title: filename });
  return true;
}
