import { useEffect, useRef, useState } from "react";
import ActionControl, { type ActionPhase } from "./components/ActionControl";
import BrandMark from "./components/BrandMark";
import InstallSheet from "./components/InstallSheet";
import ShareCatch from "./components/ShareCatch";
import {
  canShareFiles,
  requestDownloadMany,
  shareDownloadedFile,
  triggerBrowserDownload,
  triggerUrlDownload,
  type DownloadPart,
  type DownloadProgress,
} from "./lib/download";
import { extractUrlsFromText } from "./lib/extractUrl";
import { detectPlatform, formatSuccessMessage } from "./lib/feedback";
import {
  vibrateCancel,
  vibrateError,
  vibrateProgress,
  vibrateSuccess,
  vibrateTap,
} from "./lib/haptics";
import { isIosDevice, isMobileDevice, isStandaloneDisplay, prefersReducedMotion } from "./lib/motion";
import {
  clipboardFailureMessage,
  idleHint,
  labelForJobStatus,
  humanizeMessage,
  partialRecoveryMessage,
} from "./lib/statusCopy";

const RESET_MS = 3000;
const SHARE_MS = 12000;
const CATCH_MS = 420;
const IDLE_MESSAGE = "";
const SEEN_KEY = "altoque-seen";
const INSTALL_KEY = "altoque-install-hide";
const PLATFORMS =
  "TikTok, Instagram, Facebook, X, Threads, Pinterest, Reddit, Vimeo y Bluesky";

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

function actionLabel(
  phase: ActionPhase,
  jobStatus: string | undefined,
  percent: number | null,
  progressMessage?: string,
): string {
  if (phase === "idle") return "Pegar y descargar";
  if (phase === "reading") return "Leyendo el portapapeles…";
  if (phase === "transferring") return "Guardando…";
  if (phase === "success") return "Archivo listo";
  if (phase === "error") return "No pudimos descargar este enlace";
  if (phase === "cancelled") return "Descarga cancelada";
  return labelForJobStatus(jobStatus, percent, progressMessage);
}

function MediaStack() {
  return (
    <div className="media-stack" aria-hidden="true">
      <div className="print print-left" />
      <div className="print print-right"><span /></div>
      <div className="print print-reel">
        <span className="play-mark" />
        <span className="film-track" />
      </div>
      <span className="save-mark" />
    </div>
  );
}

export default function App() {
  const inFlight = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const sharedHandled = useRef(false);
  const lastTick = useRef(0);
  const [phase, setPhase] = useState<ActionPhase>("idle");
  const [jobStatus, setJobStatus] = useState<string | undefined>(undefined);
  const [message, setMessage] = useState(IDLE_MESSAGE);
  const [percent, setPercent] = useState<number | null>(null);
  const [progressMessage, setProgressMessage] = useState<string | undefined>(undefined);
  const [installEvent, setInstallEvent] = useState<BeforeInstallPromptEvent | null>(null);
  const [installDismissed, setInstallDismissed] = useState(() => installHidden());
  const [installReady, setInstallReady] = useState(false);
  const [lastFile, setLastFile] = useState<{ blob: Blob; filename: string } | null>(null);
  const [shareUntil, setShareUntil] = useState(0);
  const [catching, setCatching] = useState(false);
  const [catchPlatform, setCatchPlatform] = useState("Enlace");
  const [showPlatforms, setShowPlatforms] = useState(false);
  const mobile = isMobileDevice();
  const ios = isIosDevice();

  const busy = phase === "reading" || phase === "working" || phase === "transferring";
  const canShareLast = Boolean(lastFile && canShareFiles(lastFile.blob, lastFile.filename));
  const installOpen =
    installReady &&
    !installDismissed &&
    !isStandaloneDisplay() &&
    !busy &&
    !catching &&
    Boolean(installEvent || ios);

  useEffect(() => {
    if (phase !== "success" && phase !== "error" && phase !== "cancelled") {
      return;
    }
    const timer = window.setTimeout(() => {
      setPhase("idle");
      setJobStatus(undefined);
      setMessage(IDLE_MESSAGE);
      setPercent(null);
    }, RESET_MS);
    return () => window.clearTimeout(timer);
  }, [phase]);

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
    setPhase("error");
    setJobStatus("FAILED");
    setMessage(nextMessage);
    setPercent(null);
    vibrateError();
  }

  function dismissInstall() {
    hideInstall();
    setInstallDismissed(true);
  }

  function applyProgress(progress: DownloadProgress) {
    setJobStatus(progress.status);
    setPercent(progress.percent);
    setProgressMessage(progress.message);
    setMessage(labelForJobStatus(progress.status, progress.percent, progress.message));
    if (progress.percent != null) {
      const bucket = Math.floor(progress.percent / 25);
      if (bucket > lastTick.current && progress.percent < 100) {
        lastTick.current = bucket;
        vibrateProgress();
      }
    }
  }

  async function catchAndDownload(raw: string) {
    const urls = extractUrlsFromText(raw);
    const platform = urls[0] ? detectPlatform(urls[0]) : "Enlace";
    setCatchPlatform(platform);
    setCatching(true);
    setMessage(`${platform} recibido`);
    vibrateTap();
    await new Promise((resolve) => window.setTimeout(resolve, catchDelay()));
    setCatching(false);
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
      setMessage("Ese enlace ya se descargó en esta sesión. Bajando otra vez…");
    }

    inFlight.current = true;
    lastTick.current = 0;
    const controller = new AbortController();
    abortRef.current = controller;
    setPhase("working");
    setJobStatus(urls.length > 1 ? "QUEUED" : "ANALYZING");
    setMessage(urls.length > 1 ? `Preparando ${urls.length} enlaces…` : "Detectando publicación…");
    setPercent(null);

    try {
      const file = await requestDownloadMany(target, applyProgress, controller.signal);
      setPhase("transferring");
      setJobStatus("READY");
      setPercent(100);
      setMessage("Guardando…");

      if (file.parts && file.parts.length > 0) {
        await triggerDownloadParts(file.parts);
        setLastFile(null);
        rememberUrls(target);
        setPhase("success");
        setPercent(100);
        setMessage(
          file.partial
            ? partialRecoveryMessage(file.filesRecovered, file.filesTotal)
            : file.savedViaBrowser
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
      setPhase("success");
      setPercent(100);
      setMessage(
        file.partial
          ? partialRecoveryMessage(file.filesRecovered, file.filesTotal)
          : file.savedViaBrowser
            ? "Descarga iniciada. Revisa las descargas del navegador."
            : formatSuccessMessage({
                platform: target.length > 1 ? `${target.length} enlaces` : detectPlatform(target[0]),
                filename: file.filename,
                size: file.size,
              }),
      );
      vibrateSuccess();
    } catch (error) {
      const nextMessage = humanizeMessage(
        error instanceof Error ? error.message : "No pudimos descargar este enlace.",
      );
      if (nextMessage === "Descarga cancelada" || nextMessage === "Descarga cancelada." || controller.signal.aborted) {
        setPhase("cancelled");
        setJobStatus("CANCELLED");
        setPercent(null);
        setMessage("Descarga cancelada");
        vibrateCancel();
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

    if (busy) {
      return;
    }

    setPhase("reading");
    setJobStatus(undefined);
    setMessage("Leyendo el portapapeles…");
    setPercent(null);

    try {
      const text = await readClipboardText();
      await downloadFromText(text);
    } catch {
      fail(clipboardFailureMessage(mobile));
    }
  }

  function handleCancel() {
    abortRef.current?.abort();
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

  const label = actionLabel(phase, jobStatus, percent, progressMessage);
  const statusTone =
    phase === "error" ? "error" : phase === "success" ? "success" : message ? "default" : "muted";

  return (
    <main className="app-shell" data-phase={phase} data-catching={catching ? "true" : "false"}>
      <div className="app-column">
        <header className="app-header">
          <BrandMark />
        </header>

        <section className="app-main" aria-labelledby="app-title">
          <MediaStack />
          <h1 id="app-title" className="app-title">
            Guarda lo que te gusta.
          </h1>
          <p className="app-hint">{idleHint(mobile)}</p>
          {catching ? <ShareCatch platform={catchPlatform} /> : null}

          <ActionControl
            phase={phase}
            label={label}
            percent={percent}
            busy={busy}
            onActivate={() => {
              void handlePasteAndDownload();
            }}
          />

          <div className="feedback-area">
            <div className="secondary-actions">
              {busy && phase !== "reading" ? (
                <button type="button" className="text-btn" onClick={handleCancel}>
                  Cancelar
                </button>
              ) : null}
              {canShareLast && lastFile ? (
                <button type="button" className="text-btn" onClick={handleShareFile}>
                  Compartir archivo
                </button>
              ) : null}
            </div>

            <p
              className={`app-status${message && message === label ? " sr-only" : ""}`}
              data-tone={statusTone}
              role="status"
              aria-live="polite"
            >
              {message}
            </p>
          </div>
          <div className="networks">
            <button
              type="button"
              className="text-btn"
              aria-expanded={showPlatforms}
              aria-controls="platform-list"
              onClick={() => setShowPlatforms((open) => !open)}
            >
              Redes soportadas <span className="chevron" aria-hidden="true" />
            </button>
            <div id="platform-list">
              {showPlatforms ? <p className="app-platforms">{PLATFORMS}.</p> : null}
            </div>
          </div>
        </section>

        <footer className="app-footer">
          <p className="app-legal">Descarga solo contenido público que tengas derecho a guardar.</p>
        </footer>
      </div>

      {installOpen ? (
        <InstallSheet ios={ios && !installEvent} onInstall={handleInstall} onDismiss={dismissInstall} />
      ) : null}
    </main>
  );
}

type BeforeInstallPromptEvent = Event & {
  prompt: () => Promise<void>;
};
