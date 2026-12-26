import { lazy, Suspense, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

const PulseScene = lazy(() => import("./components/PulseScene"));
import InstallSheet from "./components/InstallSheet";
import OrbitRing from "./components/OrbitRing";
import ShareCatch from "./components/ShareCatch";
import {
  canShareFiles,
  requestDownloadMany,
  shareDownloadedFile,
  triggerBrowserDownload,
  triggerUrlDownload,
  type DownloadPart,
} from "./lib/download";
import { extractUrlsFromText } from "./lib/extractUrl";
import { detectPlatform, formatSuccessMessage, platformTint } from "./lib/feedback";
import {
  vibrateCancel,
  vibrateError,
  vibrateProgress,
  vibrateSuccess,
  vibrateTap,
} from "./lib/haptics";
import {
  enableOrientation,
  isIosDevice,
  isLowEndDevice,
  isStandaloneDisplay,
  prefersReducedMotion,
} from "./lib/motion";

type Status = "idle" | "working" | "success" | "error";

const RESET_MS = 3000;
const SHARE_MS = 12000;
const CATCH_MS = 780;
const IDLE_MESSAGE = "";
const SEEN_KEY = "altoque-seen";
const INSTALL_KEY = "altoque-install-hide";
const PLATFORMS =
  "TikTok, Instagram, Facebook, X, Threads, Shorts, Pinterest, Reddit, Vimeo y Bluesky";

async function readClipboardText(): Promise<string> {
  if (!navigator.clipboard?.readText) {
    throw new Error("clipboard unavailable");
  }
  return navigator.clipboard.readText();
}

function seenUrls(): Set<string> {
  try {
    return new Set(JSON.parse(sessionStorage.getItem(SEEN_KEY) || "[]") as string[]);
  } catch {
    return new Set();
  }
}

function rememberUrls(urls: string[]) {
  const next = seenUrls();
  urls.forEach((url) => next.add(url));
  sessionStorage.setItem(SEEN_KEY, JSON.stringify([...next]));
}

function installHidden(): boolean {
  try {
    return localStorage.getItem(INSTALL_KEY) === "1";
  } catch {
    return false;
  }
}

function hideInstall() {
  try {
    localStorage.setItem(INSTALL_KEY, "1");
  } catch {
    // Private mode can block storage; the sheet can still close for this visit.
  }
}

function catchDelay(): number {
  if (prefersReducedMotion() || import.meta.env.MODE === "test") {
    return 0;
  }
  return CATCH_MS;
}

async function triggerDownloadParts(parts: DownloadPart[]): Promise<void> {
  for (const part of parts) {
    if (part.blob) {
      triggerBrowserDownload(part.blob, part.filename);
    } else if (part.url) {
      triggerUrlDownload(part.url);
    }
    await new Promise((resolve) => window.setTimeout(resolve, 120));
  }
}

export default function App() {
  const buttonRef = useRef<HTMLButtonElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const inFlight = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const sharedHandled = useRef(false);
  const motionAsked = useRef(false);
  const lastTick = useRef(0);
  const [status, setStatus] = useState<Status>("idle");
  const [message, setMessage] = useState(IDLE_MESSAGE);
  const [percent, setPercent] = useState<number | null>(null);
  const [installEvent, setInstallEvent] = useState<BeforeInstallPromptEvent | null>(null);
  const [installDismissed, setInstallDismissed] = useState(() => installHidden());
  const [installReady, setInstallReady] = useState(false);
  const [lastFile, setLastFile] = useState<{ blob: Blob; filename: string } | null>(null);
  const [shareUntil, setShareUntil] = useState(0);
  const [catching, setCatching] = useState(false);
  const [catchPlatform, setCatchPlatform] = useState("Enlace");
  const [catchTint, setCatchTint] = useState<number | null>(null);
  const [showPlatforms, setShowPlatforms] = useState(false);
  const [magnet, setMagnet] = useState({ x: 0, y: 0 });
  const fancy = !prefersReducedMotion() && !isLowEndDevice();
  const ios = isIosDevice();

  const busy = status === "working";
  const canShareLast = Boolean(lastFile && canShareFiles(lastFile.blob, lastFile.filename));
  const installOpen =
    installReady &&
    !installDismissed &&
    !isStandaloneDisplay() &&
    !busy &&
    !catching &&
    Boolean(installEvent || ios);

  useEffect(() => {
    if (status !== "success" && status !== "error") {
      return;
    }
    const timer = window.setTimeout(() => {
      setStatus("idle");
      setMessage(IDLE_MESSAGE);
      setPercent(null);
    }, RESET_MS);
    return () => window.clearTimeout(timer);
  }, [status]);

  useEffect(() => {
    if (!shareUntil) {
      return;
    }
    const timer = window.setTimeout(() => {
      setLastFile(null);
      setShareUntil(0);
    }, Math.max(shareUntil - Date.now(), 0));
    return () => window.clearTimeout(timer);
  }, [shareUntil]);

  useEffect(() => {
    function onInstallPrompt(event: Event) {
      event.preventDefault();
      setInstallEvent(event as BeforeInstallPromptEvent);
    }
    window.addEventListener("beforeinstallprompt", onInstallPrompt);
    return () => window.removeEventListener("beforeinstallprompt", onInstallPrompt);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => setInstallReady(true), 1600);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!installOpen) {
      return;
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        dismissInstall();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [installOpen]);

  useEffect(() => {
    if (sharedHandled.current) {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const shared = params.get("url") || params.get("text") || params.get("title");
    if (shared) {
      sharedHandled.current = true;
      window.history.replaceState({}, "", window.location.pathname);
      void catchAndDownload(shared);
    }
  }, []);

  useEffect(() => {
    function onPaste(event: ClipboardEvent) {
      const text = event.clipboardData?.getData("text") ?? "";
      if (extractUrlsFromText(text).length) {
        event.preventDefault();
        void downloadFromText(text);
      }
    }
    function onDrop(event: DragEvent) {
      event.preventDefault();
      const text = event.dataTransfer?.getData("text") ?? "";
      if (text) {
        void downloadFromText(text);
      }
    }
    function onDragOver(event: DragEvent) {
      event.preventDefault();
    }
    window.addEventListener("paste", onPaste);
    window.addEventListener("drop", onDrop);
    window.addEventListener("dragover", onDragOver);
    return () => {
      window.removeEventListener("paste", onPaste);
      window.removeEventListener("drop", onDrop);
      window.removeEventListener("dragover", onDragOver);
    };
  }, []);

  function fail(nextMessage: string) {
    setStatus("error");
    setMessage(nextMessage);
    setPercent(null);
    vibrateError();
  }

  function dismissInstall() {
    hideInstall();
    setInstallDismissed(true);
  }

  async function askMotion() {
    if (motionAsked.current) {
      return;
    }
    motionAsked.current = true;
    await enableOrientation();
  }

  async function catchAndDownload(raw: string) {
    const urls = extractUrlsFromText(raw);
    const platform = urls[0] ? detectPlatform(urls[0]) : "Enlace";
    setCatchPlatform(platform);
    setCatchTint(platformTint(platform));
    setCatching(true);
    setMessage(`${platform} recibido`);
    vibrateTap();
    await new Promise((resolve) => window.setTimeout(resolve, catchDelay()));
    setCatching(false);
    setCatchTint(null);
    await downloadFromText(raw);
  }

  async function downloadFromText(raw: string) {
    if (inFlight.current) {
      return;
    }

    const urls = extractUrlsFromText(raw);
    if (!urls.length) {
      fail("No hay un enlace https en el portapapeles.");
      return;
    }

    const fresh = urls.filter((url) => !seenUrls().has(url));
    const target = fresh.length ? fresh : urls;
    if (!fresh.length) {
      setMessage("Ese enlace ya se descargo en esta sesion. Bajando otra vez...");
    }

    inFlight.current = true;
    lastTick.current = 0;
    const controller = new AbortController();
    abortRef.current = controller;
    setStatus("working");
    setMessage(urls.length > 1 ? `Preparando ${urls.length} enlaces...` : "Descargando...");
    setPercent(null);

    try {
      const file = await requestDownloadMany(
        target,
        (progress) => {
          setMessage(progress.message);
          setPercent(progress.percent);
          if (progress.percent != null) {
            const bucket = Math.floor(progress.percent / 25);
            if (bucket > lastTick.current && progress.percent < 100) {
              lastTick.current = bucket;
              vibrateProgress();
            }
          }
        },
        controller.signal,
      );
      if (file.parts && file.parts.length > 0) {
        await triggerDownloadParts(file.parts);
        setLastFile(null);
        rememberUrls(target);
        setStatus("success");
        setPercent(100);
        setMessage(
          file.savedViaBrowser
            ? `Descarga iniciada: ${file.parts.length} archivos. Revisa las descargas del navegador.`
            : formatSuccessMessage({
                platform: target.length > 1 ? `${target.length} enlaces` : detectPlatform(target[0]),
                filename: `${file.parts.length} archivos`,
                size: file.size,
              }),
        );
        vibrateSuccess();
        return;
      }
      if (file.blob && !file.savedViaBrowser) {
        triggerBrowserDownload(file.blob, file.filename);
        setLastFile({ blob: file.blob, filename: file.filename });
        setShareUntil(Date.now() + SHARE_MS);
      } else {
        setLastFile(null);
      }
      rememberUrls(target);
      setStatus("success");
      setPercent(100);
      setMessage(
        file.savedViaBrowser
          ? "Descarga iniciada. Revisa las descargas del navegador."
          : formatSuccessMessage({
              platform: target.length > 1 ? `${target.length} enlaces` : detectPlatform(target[0]),
              filename: file.filename,
              size: file.size,
            }),
      );
      vibrateSuccess();
    } catch (error) {
      const nextMessage = error instanceof Error ? error.message : "No se pudo descargar.";
      if (nextMessage === "Descarga cancelada." || controller.signal.aborted) {
        setStatus("idle");
        setPercent(null);
        setMessage("Descarga cancelada.");
        vibrateCancel();
        window.setTimeout(() => {
          setMessage((current) => (current === "Descarga cancelada." ? IDLE_MESSAGE : current));
        }, 1600);
        return;
      }
      fail(nextMessage);
    } finally {
      inFlight.current = false;
      abortRef.current = null;
    }
  }

  async function handlePasteAndDownload() {
    vibrateTap();
    void askMotion();

    if (busy) {
      abortRef.current?.abort();
      return;
    }

    setStatus("working");
    setMessage("Leyendo el portapapeles...");

    try {
      const text = await readClipboardText();
      await downloadFromText(text);
    } catch {
      fail("No pude leer el portapapeles. Copia el enlace y pegalo con Ctrl+V.");
    }
  }

  async function handleInstall() {
    if (!installEvent) {
      return;
    }
    await installEvent.prompt();
    setInstallEvent(null);
    dismissInstall();
  }

  async function handleShareFile() {
    if (!lastFile) {
      return;
    }
    try {
      await shareDownloadedFile(lastFile.blob, lastFile.filename);
    } catch {
      // Sharing is optional and can be cancelled by the user.
    }
  }

  function magnetFromEvent(event: ReactPointerEvent<HTMLDivElement>) {
    if (!fancy || !wrapRef.current) {
      return;
    }
    const rect = wrapRef.current.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width - 0.5) * 16;
    const y = ((event.clientY - rect.top) / rect.height - 0.5) * 16;
    setMagnet({
      x: Math.max(-10, Math.min(10, x)),
      y: Math.max(-10, Math.min(10, y)),
    });
  }

  function resetMagnet() {
    setMagnet({ x: 0, y: 0 });
  }

  const buttonLabel =
    status === "working"
      ? "Cancelar"
      : status === "success"
        ? "Listo"
        : "Pegar y descargar";

  return (
    <main
      className="stage relative min-h-dvh overflow-hidden bg-void text-ink"
      data-status={status}
      data-catching={catching ? "true" : "false"}
    >
      <Suspense fallback={<div className="pulse-fallback pointer-events-none absolute inset-0" />}>
        <PulseScene status={status} anchorRef={buttonRef} catching={catching} tint={catchTint} />
      </Suspense>
      <div className="stage-scrim-top pointer-events-none absolute inset-x-0 top-0 z-[1]" />
      <div className="stage-scrim-bottom pointer-events-none absolute inset-x-0 bottom-0 z-[1]" />
      {catching ? <ShareCatch platform={catchPlatform} /> : null}

      <header className="stage-header absolute inset-x-0 z-10 px-6 text-center">
        <img
          src="/logo.png"
          alt="Al Toque"
          className="stage-logo mx-auto h-auto w-[min(78vw,18.5rem)] sm:w-[22rem]"
        />
        <p className="stage-tagline mt-3 text-base font-medium sm:text-lg">
          Un toque. El reel queda tuyo.
        </p>
      </header>

      <div
        ref={wrapRef}
        className="stage-cta-wrap absolute z-10"
        style={{ ["--mx" as string]: `${magnet.x}px`, ["--my" as string]: `${magnet.y}px` }}
        onPointerDown={magnetFromEvent}
        onPointerMove={(event) => {
          if (event.buttons) {
            magnetFromEvent(event);
          }
        }}
        onPointerUp={resetMagnet}
        onPointerCancel={resetMagnet}
        onPointerLeave={resetMagnet}
      >
        <OrbitRing status={status} percent={percent} />
        {status === "success" ? <span className="success-burst" aria-hidden="true" /> : null}
        <button
          ref={buttonRef}
          type="button"
          onClick={handlePasteAndDownload}
          aria-busy={busy}
          aria-label={buttonLabel}
          data-status={status}
          data-glass={fancy ? "true" : "false"}
          className={`paste-btn stage-cta grid h-full w-full place-items-center rounded-full text-center font-display text-2xl leading-tight text-void transition-transform duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ink focus-visible:ring-offset-4 focus-visible:ring-offset-void sm:text-[1.7rem] ${
            status === "success"
              ? "bg-ok"
              : status === "error"
                ? "bg-warn"
                : "bg-pulse"
          }`}
        >
          {status === "working" ? (
            <span className="flex flex-col items-center gap-1">
              <span>Cancelar</span>
              {percent != null ? <span className="text-lg font-sans font-semibold">{percent}%</span> : null}
            </span>
          ) : status === "success" ? (
            <span className="flex flex-col items-center gap-2">
              <CheckIcon />
              Listo
            </span>
          ) : (
            <span>
              Pegar y
              <br />
              descargar
            </span>
          )}
        </button>
      </div>

      <div className="stage-feedback absolute left-1/2 z-10 w-[min(92vw,24rem)] -translate-x-1/2">
        <p
          className={`text-center text-base font-medium leading-6 ${
            message
              ? `status-chip ${
                  status === "error" ? "text-warn" : status === "success" ? "text-ok" : "text-ink"
                }`
              : "sr-only"
          }`}
          role="status"
        >
          {message}
        </p>

        {canShareLast && lastFile ? (
          <button
            type="button"
            onClick={handleShareFile}
            className="mx-auto mt-3 block min-h-11 text-sm font-medium text-ink underline decoration-ink/50 underline-offset-4"
          >
            Compartir archivo
          </button>
        ) : null}
      </div>

      <footer className="stage-footer absolute inset-x-0 z-10 px-6 text-center text-sm leading-6">
        <p>Solo contenido público. Descarga lo que tengas derecho a guardar.</p>
        <button
          type="button"
          className="mt-1 min-h-11 font-medium underline decoration-ink/60 underline-offset-4"
          aria-expanded={showPlatforms}
          onClick={() => setShowPlatforms((open) => !open)}
        >
          Redes soportadas
        </button>
        {showPlatforms ? <p className="stage-platforms mt-1">{PLATFORMS}.</p> : null}
      </footer>

      {installOpen ? (
        <InstallSheet ios={ios && !installEvent} onInstall={handleInstall} onDismiss={dismissInstall} />
      ) : null}
    </main>
  );
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-8 w-8" aria-hidden="true">
      <path
        d="M5 12.5 10 17.5 19 7.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

type BeforeInstallPromptEvent = Event & {
  prompt: () => Promise<void>;
};
