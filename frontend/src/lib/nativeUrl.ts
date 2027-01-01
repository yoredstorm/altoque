const TRACKING_PARAMS = new Set([
  "utm_source",
  "utm_medium",
  "utm_campaign",
  "utm_term",
  "utm_content",
  "utm_id",
  "fbclid",
  "gclid",
  "igsh",
  "igshid",
  "si",
  "feature",
  "pp",
  "ref",
  "ref_src",
  "ref_url",
  "s",
  "t",
  "mibextid",
]);

type Adapter = {
  suffixes: string[];
  patterns: RegExp[];
};

const ADAPTERS: Adapter[] = [
  {
    suffixes: ["tiktok.com"],
    patterns: [/\/video\/\d+/i, /\/photo\/\d+/i, /^\/t\/[\w-]+/i, /^\/[\w-]+\/?$/i],
  },
  { suffixes: ["instagram.com"], patterns: [/\/(p|reel|tv)\/[\w-]+/i] },
  {
    suffixes: ["facebook.com", "fb.watch"],
    patterns: [/\/reel\/\d+/i, /\/videos\/\d+/i, /\/watch/i, /\/share\//i, /^\/[\w.-]+\/?$/i],
  },
  { suffixes: ["x.com", "twitter.com"], patterns: [/\/status\/\d+/i] },
  { suffixes: ["threads.net", "threads.com"], patterns: [/\/post\/[\w-]+/i, /\/t\/[\w-]+/i] },
  { suffixes: ["pinterest.com", "pin.it"], patterns: [/\/pin\/[\w-]+/i, /^\/[\w-]+\/?$/i] },
  { suffixes: ["reddit.com", "redd.it"], patterns: [/\/comments\/[\w]+/i, /^\/[\w]+\/?$/i] },
  { suffixes: ["vimeo.com"], patterns: [/\/\d+/i] },
  { suffixes: ["bsky.app"], patterns: [/\/profile\/[^/]+\/post\/[\w]+/i] },
  {
    suffixes: ["youtube.com", "youtube-nocookie.com"],
    patterns: [/^\/watch\/?$/i, /^\/shorts\/[\w-]{6,}\/?$/i],
  },
  { suffixes: ["youtu.be"], patterns: [/^\/[\w-]{6,}\/?$/i] },
];

function isYoutubeHost(host: string): boolean {
  return (
    host === "youtu.be" ||
    host.endsWith(".youtu.be") ||
    host === "youtube.com" ||
    host.endsWith(".youtube.com") ||
    host === "youtube-nocookie.com" ||
    host.endsWith(".youtube-nocookie.com")
  );
}

export class NativeUrlError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "NativeUrlError";
  }
}

export function validatePublicationUrl(raw: string): string {
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    throw new NativeUrlError("Pega un enlace válido.");
  }
  if (parsed.protocol !== "https:") {
    throw new NativeUrlError("Solo se aceptan enlaces https.");
  }
  if (parsed.username || parsed.password) {
    throw new NativeUrlError("El enlace no es válido.");
  }
  const host = parsed.hostname.toLowerCase().replace(/\.$/, "");
  if (!host) {
    throw new NativeUrlError("El enlace no es válido.");
  }
  if (parsed.port && parsed.port !== "443") {
    throw new NativeUrlError("El enlace no es válido.");
  }
  const adapter = ADAPTERS.find((item) =>
    item.suffixes.some((suffix) => host === suffix || host.endsWith(`.${suffix}`)),
  );
  if (!adapter) {
    throw new NativeUrlError("Esa red no está soportada.");
  }
  if (!adapter.patterns.some((pattern) => pattern.test(parsed.pathname))) {
    throw new NativeUrlError("Pega el enlace de una publicación concreta.");
  }
  const youtube = isYoutubeHost(host);
  if (youtube && /^\/watch\/?$/i.test(parsed.pathname) && !parsed.searchParams.get("v")) {
    throw new NativeUrlError("Pega el enlace de una publicación concreta.");
  }
  const query = [...parsed.searchParams.entries()].filter(([key]) => {
    const name = key.toLowerCase();
    if (TRACKING_PARAMS.has(name)) {
      return false;
    }
    return youtube ? name === "v" : true;
  });
  const path = parsed.pathname !== "/" && parsed.pathname.endsWith("/")
    ? parsed.pathname.slice(0, -1)
    : parsed.pathname || "/";
  const search = new URLSearchParams(query).toString();
  return `https://${host}${path}${search ? `?${search}` : ""}`;
}
