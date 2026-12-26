import { apiUrl } from "./api";

export type ApiError = {
  error: string;
  message: string;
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
  const response = await fetch(apiUrl("/api/download"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });

  if (!response.ok) {
    let message = "No se pudo descargar este enlace.";
    try {
      const body = (await response.json()) as ApiError;
      if (body.message) {
        message = body.message;
      }
    } catch {
      // Keep the generic message when the API does not return JSON.
    }
    throw new Error(message);
  }

  const blob = await response.blob();
  return {
    blob,
    filename: filenameFromDisposition(response.headers.get("content-disposition")),
    size: blob.size,
    type: blob.type || response.headers.get("content-type") || "application/octet-stream",
  };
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
