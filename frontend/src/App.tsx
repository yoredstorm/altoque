import MediaStack from "./components/MediaStack";
import MediaViewer, { QueueViewer } from "./components/MediaViewer";
import Options from "./components/Options";
import { Receiver, Transfer } from "./components/Transfer";
import { duplicate, remember, pocket } from "./lib/pocket";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import ActionControl, { type ActionPhase } from "./components/ActionControl";
import BrandMark from "./components/BrandMark";
import InstallSheet from "./components/InstallSheet";
import ShareCatch from "./components/ShareCatch";
import {
  type JobHandle,
  type Mode,
  requestDownloadMany,
  triggerBrowserDownload,
  triggerUrlDownload,
  type DownloadPart,
  type DownloadProgress,
} from "./lib/download";
import { readClipboardText } from "./lib/clipboard";
import { extractUrlsFromText } from "./lib/extractUrl";
import { isNativeApp } from "./lib/native";
import { AltoqueDownloader } from "./plugins/altoqueDownloader";
import { detectPlatform, formatSuccessMessage } from "./lib/feedback";
import {
  vibratePartial,
  vibrateError,
  vibrateProgress,
  vibrateStart,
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
const SHARE_MS = 90000;
const CATCH_MS = 420;
const IDLE_MESSAGE = "";
type Task = { url: string; mode: Mode; retry?: number[]; resume?: JobHandle };

const INSTALL_KEY = "altoque-install-hide";
const WEB_PLATFORMS = "TikTok, Instagram, Facebook, X, Threads, Pinterest, Reddit, Vimeo y Bluesky";
const NATIVE_PLATFORMS =
  "YouTube, TikTok, Instagram, Facebook, X, Threads, Pinterest, Reddit, Vimeo y Bluesky";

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

function waitUntilOnline(signal: AbortSignal): Promise<void> {
  if (typeof navigator === "undefined" || navigator.onLine !== false) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      window.removeEventListener("online", onOnline);
      signal.removeEventListener("abort", onAbort);
    };
    const onOnline = () => {
      if (navigator.onLine === false) return;
      cleanup();
      resolve();
    };
    const onAbort = () => {
      cleanup();
      reject(new DOMException("Aborted", "AbortError"));
    };
    window.addEventListener("online", onOnline);
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

async function triggerDownloadParts(parts: DownloadPart[], signal: AbortSignal): Promise<void> {
  for (const part of parts) {
    signal.throwIfAborted();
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
  queuePosition?: number | null,
): string {
  if (phase === "idle") return "Pegar y descargar";
  if (phase === "reading") return "Leyendo el portapapeles…";
  if (phase === "transferring") return "Iniciando descarga…";
  if (phase === "partial") return "Descarga parcial";
  if (phase === "success") return "Archivo listo";
  if (phase === "error") return "No se pudo descargar";
  if (phase === "cancelled") return "Descarga cancelada";
  return labelForJobStatus(jobStatus, percent, progressMessage, queuePosition);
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
  const [queuePosition, setQueuePosition] = useState<number | null>(null);
  const [installEvent, setInstallEvent] = useState<BeforeInstallPromptEvent | null>(null);
  const [installDismissed, setInstallDismissed] = useState(() => installHidden());
  const [installReady, setInstallReady] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [media, setMedia] = useState<DownloadPart[]>([]);
  const [mediaPartial, setMediaPartial] = useState(false);
  const [mediaMissing, setMediaMissing] = useState<number[]>([]);
  const [viewerIndex, setViewerIndex] = useState(0);
  const [viewer, setViewer] = useState<"media" | "queue" | null>(null);
  const [activePlatform, setActivePlatform] = useState("Al Toque");
  const [transfer, setTransfer] = useState<JobHandle>();
  const [accepted, setAccepted] = useState(false);
  const [pending, setPending] = useState(() => pocket());
  const [receive] = useState(() => /^#recibir=([a-f0-9]{32})\.([\w-]{43})$/.exec(location.hash));
  const [options, setOptions] = useState(false);
  const [retry, setRetry] = useState<Task>();
  const [notice, setNotice] = useState("");
  const queue = useRef<Task[]>([]);
  const [waitingTasks, setWaitingTasks] = useState<string[]>([]);
  const waiting = waitingTasks.length;
  const startedAt = useRef(0);
  const [shareUntil, setShareUntil] = useState(0);
  const [catching, setCatching] = useState(false);
  const [catchPlatform, setCatchPlatform] = useState("Enlace");
  const [showPlatforms, setShowPlatforms] = useState(false);
  const mobile = isMobileDevice();
  const ios = isIosDevice();

  const busy = phase === "reading" || phase === "working" || phase === "transferring";
  let canShareLast = false;
  try {
    canShareLast = !!(
      files.length &&
      typeof navigator.share === "function" &&
      navigator.canShare?.({ files })
    );
  } catch {
    /* File sharing is platform dependent. */
  }
  const installOpen =
    !receive &&
    !options &&
    !viewer &&
    !pending &&
    installReady &&
    !installDismissed &&
    !isStandaloneDisplay() &&
    !isNativeApp() &&
    !busy &&
    !catching &&
    Boolean(installEvent || ios);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 4500);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (phase !== "success" && phase !== "error" && phase !== "cancelled") {
      return;
    }
    const timer = window.setTimeout(() => {
      setPhase("idle");
      setJobStatus(undefined);
      setMessage(IDLE_MESSAGE);
      setPercent(null);
      setQueuePosition(null);
    }, RESET_MS);
    return () => window.clearTimeout(timer);
  }, [phase]);

  useEffect(() => {
    if (!shareUntil) {
      return;
    }
    const timer = window.setTimeout(
      () => {
        setFiles([]);
        setMedia([]);
        setViewer(null);
        setShareUntil(0);
      },
      Math.max(shareUntil + (viewer ? 210000 : 0) - Date.now(), 0),
    );
    return () => window.clearTimeout(timer);
  }, [shareUntil, viewer]);

  useEffect(() => {
    if (!shareUntil) return;
    const timer = window.setTimeout(() => setTransfer(undefined), Math.max(0, shareUntil - Date.now()));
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
  const onShared = useEffectEvent(catchAndDownload);
  const onExternalText = useEffectEvent(downloadFromText);
  const onLaunch = useEffectEvent((action: string) => {
    if (action === "paste") {
      void handlePasteAndDownload();
    }
  });

  useEffect(() => {
    if (receive) {
      history.replaceState({}, "", location.pathname);
      return;
    }
    if (sharedHandled.current) {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const shared = params.get("url") || params.get("text") || params.get("title");
    if (shared) {
      sharedHandled.current = true;
      window.history.replaceState({}, "", window.location.pathname);
      void onShared(shared);
    }
  }, [receive]);

  useEffect(() => {
    if (!isNativeApp() || receive) {
      return;
    }
    let removed = false;
    let shareHandle: { remove: () => Promise<void> } | undefined;
    let launchHandle: { remove: () => Promise<void> } | undefined;
    void Promise.all([
      AltoqueDownloader.getSharedText(),
      AltoqueDownloader.getLaunchAction(),
    ])
      .then(([shared, launch]) => {
        if (removed) return;
        let pending = false;
        if (shared.text) {
          pending = true;
          void onShared(shared.text);
        }
        if (launch.action) {
          pending = true;
          onLaunch(launch.action);
        }
        if (!pending) {
          void AltoqueDownloader.ensureNotificationPermission().catch(() => undefined);
        }
      })
      .catch(() => undefined);
    void AltoqueDownloader.addListener("share", (event) => {
      if (event.text) {
        void onShared(event.text);
      }
    }).then((listener) => {
      shareHandle = listener;
    });
    void AltoqueDownloader.addListener("launch", (event) => {
      if (event.action) {
        onLaunch(event.action);
      }
    }).then((listener) => {
      launchHandle = listener;
    });
    return () => {
      removed = true;
      void shareHandle?.remove();
      void launchHandle?.remove();
    };
  }, [receive]);

  useEffect(() => {
    if (receive) return;
    function onPaste(event: ClipboardEvent) {
      const text = event.clipboardData?.getData("text") ?? "";
      if (extractUrlsFromText(text).length) {
        event.preventDefault();
        void onExternalText(text);
      }
    }
    function onDrop(event: DragEvent) {
      event.preventDefault();
      const text = event.dataTransfer?.getData("text") ?? "";
      if (text) {
        void onExternalText(text);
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
  }, [receive]);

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
    setQueuePosition(progress.queuePosition ?? null);
    setMessage(labelForJobStatus(progress.status, progress.percent, progress.message, progress.queuePosition));
    if (progress.percent != null) {
      const bucket = Math.floor(progress.percent / 25);
      if (bucket > lastTick.current && progress.percent < 100) {
        lastTick.current = bucket;
        if (Date.now() - startedAt.current > 4500) {
          vibrateProgress();
          startedAt.current = Date.now();
        }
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

  async function downloadFromText(raw: string, mode: Mode = "auto") {
    const urls = extractUrlsFromText(raw);
    if (!urls.length) {
      if (inFlight.current) setNotice("Copia un enlace https para añadirlo.");
      else fail("No hay un enlace https en el portapapeles.");
      return;
    }
    let note = "";
    for (const url of urls) {
      if (queue.current.length >= 5) {
        note = "La cola admite cinco enlaces en espera.";
        break;
      }
      if (duplicate(url, mode)) note = "Ya pediste este enlace hace poco. Se repetirá la descarga.";
      queue.current.push({ url, mode });
    }
    setNotice(note);
    setWaitingTasks(queue.current.map((task) => detectPlatform(task.url)));
    if (!inFlight.current) await drain();
  }

  async function drain() {
    if (inFlight.current) return;
    const task = queue.current.shift();
    setWaitingTasks(queue.current.map((task) => detectPlatform(task.url)));
    if (!task) return;
    inFlight.current = true;
    const { url, mode, resume } = task;
    let current = resume;
    const controller = new AbortController();
    abortRef.current = controller;
    lastTick.current = 0;
    startedAt.current = Date.now();
    setRetry(undefined);
    setPending(null);
    setTransfer(undefined);
    setFiles([]);
    setMedia([]);
    setMediaPartial(false);
    setMediaMissing([]);
    setActivePlatform(url ? detectPlatform(url) : "Al Toque");
    setViewer(null);
    setShareUntil(0);
    setAccepted(false);
    setPhase("working");
    setJobStatus("ANALYZING");
    setProgressMessage(undefined);
    setQueuePosition(null);
    setMessage(resume ? "Retomando descarga…" : "Detectando publicación…");
    setPercent(null);
    let pause = false;
    try {
      if (!isNativeApp() && navigator.onLine === false) {
        setJobStatus("QUEUED");
        setMessage("Sin conexión. Se descargará al volver la señal.");
        await waitUntilOnline(controller.signal);
        setJobStatus("ANALYZING");
        setMessage("Detectando publicación…");
      }
      vibrateStart();
      const file = await requestDownloadMany([url], applyProgress, controller.signal, {
        mode,
        retry: task.retry,
        resume,
        handoff: !mobile,
        preview: true,
        onReady: (parts) => setMedia(parts),
        started: (job) => {
          current = job;
          setAccepted(!!pocket(job));
          setPending(null);
        },
      });
      setPhase("transferring");
      setPercent(100);
      const parts = file.parts ?? [file];
      if (!file.savedToDevice) {
        if (file.parts) await triggerDownloadParts(file.parts, controller.signal);
        else if (file.blob) triggerBrowserDownload(file.blob, file.filename);
      }
      setMedia(
        parts.map(({ blob, filename, size, type, poster }) => ({ blob, filename, size, type, poster })),
      );
      setMediaPartial(Boolean(file.partial));
      setMediaMissing(file.missing ?? []);
      if (parts.every((part) => part.blob)) {
        setFiles(
          parts.map(
            (part) => new File([part.blob!], part.filename, { type: part.blob!.type || part.type }),
          ),
        );
      }
      if (!file.parts && !mobile) setTransfer(current);
      setShareUntil(Date.now() + SHARE_MS);
      if (file.partial) {
        pause = true;
        setPhase("partial");
        setMessage(partialRecoveryMessage(file.filesRecovered, file.filesTotal));
        if (url && file.missing?.length) setRetry({ url, mode: "auto", retry: file.missing });
        vibratePartial();
      } else {
        if (url && mode !== "ephemeral") remember(url, mode);
        setPhase("success");
        const reasonText =
          mode === "ephemeral"
            ? "Archivo efímero listo. Solo en el visor."
            : file.savedViaBrowser
              ? "Descarga iniciada. Revisa las descargas del navegador."
              : formatSuccessMessage({
                  platform: url ? detectPlatform(url) : "Al Toque",
                  filename: file.filename,
                  size: file.size,
                });
        setMessage(reasonText);
        vibrateSuccess();
      }
    } catch (error) {
      pause = true;
      setPercent(null);
      const failure = error instanceof Error ? error.message : "No se pudo descargar.";
      if (controller.signal.aborted || failure.toLowerCase().includes("cancelad")) {
        setMedia([]);
        setViewer(null);
        setPhase("cancelled");
        setMessage("Descarga cancelada");
      } else {
        const reason = failure;
        if (current && (error instanceof TypeError || reason.includes("seguimiento"))) {
          setPending(current);
          current = undefined;
        } else if (url) setRetry(task);
        setMedia([]);
        setViewer(null);
        fail(humanizeMessage(reason));
      }
    } finally {
      if (current && pocket()?.id === current.id) pocket(null);
      inFlight.current = false;
      abortRef.current = null;
      if (!pause && queue.current.length) void drain();
    }
  }

  async function handlePasteAndDownload(mode: Mode = "auto") {
    vibrateTap();
    if (!inFlight.current) {
      setPhase("reading");
      setMessage("Leyendo el portapapeles…");
      setPercent(null);
    }
    try {
      await downloadFromText(await readClipboardText(), mode);
    } catch {
      if (inFlight.current) setNotice(clipboardFailureMessage(mobile));
      else fail(clipboardFailureMessage(mobile));
    }
  }

  function runFirst(task: Task) {
    queue.current.unshift(task);
    void drain();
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
    try {
      await navigator.share({ files, title: files[0].name });
    } catch (error) {
      if (!(error instanceof Error && error.name === "AbortError"))
        setNotice("No se pudieron compartir los archivos.");
    }
  }

  if (receive)
    return (
      <main className="app-shell">
        <div className="app-column">
          <header className="app-header">
            <BrandMark />
          </header>
          <section className="app-main">
            <MediaStack count={1} />
            <Receiver id={receive[1]} secret={receive[2]} />
          </section>
        </div>
      </main>
    );

  const label = actionLabel(phase, jobStatus, percent, progressMessage, queuePosition);
  const statusTone =
    phase === "partial"
      ? "partial"
      : phase === "error"
        ? "error"
        : phase === "success"
          ? "success"
          : message
            ? "default"
            : "muted";

  return (
    <main className="app-shell" data-phase={phase} data-catching={catching ? "true" : "false"}>
      <div className="app-column">
        <header className="app-header">
          <BrandMark />
        </header>

        <section className="app-main" aria-labelledby="app-title">
          <MediaStack
            items={media}
            count={busy ? waiting + 1 : media.length}
            busy={busy}
            percent={percent}
            partial={mediaPartial}
            missing={mediaMissing}
            onOpen={
              busy || media.length
                ? (index) => {
                    setViewerIndex(index);
                    vibrateTap();
                    setViewer(busy ? "queue" : "media");
                  }
                : undefined
            }
          />
          {(busy || media.length > 0) && (
            <button
              className="text-btn compact-preview"
              onClick={() => {
                setViewerIndex(0);
                setViewer(busy ? "queue" : "media");
              }}
            >
              {busy ? "Ver cola de descargas" : "Abrir vista previa"}
            </button>
          )}
          {viewer === "queue" && busy && (
            <QueueViewer
              active={activePlatform}
              waiting={waitingTasks}
              percent={percent}
              close={() => setViewer(null)}
            />
          )}
          {viewer && !busy && media.length > 0 && (
            <MediaViewer
              items={media}
              initialIndex={viewerIndex}
              partial={mediaPartial}
              missing={mediaMissing}
              transfer={transfer}
              retry={
                retry?.retry
                  ? () => {
                      setViewer(null);
                      runFirst(retry);
                    }
                  : undefined
              }
              close={() => setViewer(null)}
            />
          )}
          <h1 id="app-title" className="app-title">
            Guarda lo que te gusta.
          </h1>
          <p className="app-hint">
            {busy && accepted && phase === "working" && mobile
              ? "Puedes volver a tu otra app y retomar la descarga aquí."
              : idleHint(mobile)}
          </p>
          {catching ? <ShareCatch platform={catchPlatform} /> : null}

          {options && (
            <Options
              choose={(mode) => {
                setOptions(false);
                void handlePasteAndDownload(mode);
              }}
              close={() => setOptions(false)}
            />
          )}
          <ActionControl
            onOptions={() => {
              vibrateTap();
              setOptions(true);
            }}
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
                <>
                  <button className="text-btn" onClick={() => void handlePasteAndDownload()}>
                    Añadir enlace
                  </button>
                  <button type="button" className="text-btn" onClick={handleCancel}>
                    Cancelar
                  </button>
                </>
              ) : null}
              {!busy && pending && (
                <button
                  className="text-btn"
                  onClick={() => runFirst({ url: "", mode: "auto", resume: pending })}
                >
                  Retomar descarga
                </button>
              )}
              {!busy && retry && (
                <button className="text-btn" onClick={() => runFirst(retry)}>
                  {retry.retry ? "Recuperar faltantes" : "Reintentar"}
                </button>
              )}
              {waiting > 0 && (
                <>
                  {!busy && (
                    <button className="text-btn" onClick={() => void drain()}>
                      Continuar cola
                    </button>
                  )}
                  <button
                    className="text-btn"
                    onClick={() => {
                      queue.current = [];
                      setWaitingTasks([]);
                    }}
                  >
                    Vaciar cola ({waiting})
                  </button>
                </>
              )}
              {!busy && !viewer && transfer && !mobile && <Transfer key={transfer.id} job={transfer} />}
              {canShareLast ? (
                <button type="button" className="text-btn" onClick={handleShareFile}>
                  {files.length > 1 ? "Compartir archivos" : "Compartir archivo"}
                </button>
              ) : null}
            </div>

            {notice && (
              <p className="app-status" aria-live="polite">
                {notice}
              </p>
            )}
            <p
              className={`app-status${message && message === label && phase !== "error" ? " sr-only" : ""}`}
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
              {showPlatforms && (
                <>
                  <p className="app-platforms">{(isNativeApp() ? NATIVE_PLATFORMS : WEB_PLATFORMS)}.</p>
                  <button className="text-btn" disabled={busy} onClick={() => setOptions(true)}>
                    Opciones de descarga
                  </button>
                </>
              )}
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
