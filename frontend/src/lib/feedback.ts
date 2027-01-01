export function detectPlatform(url: string): string {
  const host = safeHost(url);
  if (host.endsWith("tiktok.com")) return "TikTok";
  if (host.endsWith("instagram.com")) return "Instagram";
  if (host.endsWith("facebook.com") || host === "fb.watch" || host.endsWith(".fb.watch")) {
    return "Facebook";
  }
  if (host.endsWith("x.com") || host.endsWith("twitter.com")) return "X";
  if (host.endsWith("threads.net") || host.endsWith("threads.com")) return "Threads";
  if (host.endsWith("pinterest.com") || host.endsWith("pin.it")) return "Pinterest";
  if (host.endsWith("reddit.com") || host.endsWith("redd.it")) return "Reddit";
  if (host.endsWith("vimeo.com")) return "Vimeo";
  if (host.endsWith("bsky.app")) return "Bluesky";
  if (
    host === "youtu.be" ||
    host.endsWith(".youtu.be") ||
    host.endsWith("youtube.com") ||
    host.endsWith("youtube-nocookie.com")
  ) {
    return "YouTube";
  }
  return "Enlace";
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${Math.round(bytes / 1024)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatSuccessMessage(input: {
  platform: string;
  filename: string;
  size: number;
}): string {
  return `${input.platform} · ${input.filename} · ${formatBytes(input.size)}`;
}

function safeHost(url: string): string {
  try {
    return new URL(url).hostname.toLowerCase();
  } catch {
    return "";
  }
}
