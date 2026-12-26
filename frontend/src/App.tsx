import { lazy, Suspense, useEffect, useState } from "react";

const PulseScene = lazy(() => import("./components/PulseScene"));
import {
  requestDownloadMany,
  shareDownloadedFile,
  triggerBrowserDownload,
} from "./lib/download";
import { extractUrlsFromText } from "./lib/extractUrl";
import { detectPlatform, formatSuccessMessage } from "./lib/feedback";
import { vibrateError, vibrateSuccess } from "./lib/haptics";

type Status = "idle" | "working" | "success" | "error";

const RESET_MS = 2200;
const IDLE_MESSAGE = "Copia el enlace y toca el boton.";
const SEEN_KEY = "altoque-seen";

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

export default function App() {
  const [status, setStatus] = useState<Status>("idle");
  const [message, setMessage] = useState(IDLE_MESSAGE);
  const [percent, setPercent] = useState<number | null>(null);
  const [installEvent, setInstallEvent] = useState<BeforeInstallPromptEvent | null>(null);
  const [lastFile, setLastFile] = useState<{ blob: Blob; filename: string } | null>(null);

  const busy = status === "working";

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
    function onInstallPrompt(event: Event) {
      event.preventDefault();
      setInstallEvent(event as BeforeInstallPromptEvent);
    }
    window.addEventListener("beforeinstallprompt", onInstallPrompt);
    return () => window.removeEventListener("beforeinstallprompt", onInstallPrompt);
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const shared = params.get("url") || params.get("text") || params.get("title");
    if (shared) {
      void downloadFromText(shared);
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

  async function downloadFromText(raw: string) {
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

    setStatus("working");
    setMessage(urls.length > 1 ? `Preparando ${urls.length} enlaces...` : "Descargando...");
    setPercent(4);

    try {
      const file = await requestDownloadMany(target, (progress) => {
        setMessage(progress.message);
        setPercent(progress.percent);
      });
      triggerBrowserDownload(file.blob, file.filename);
      rememberUrls(target);
      setLastFile({ blob: file.blob, filename: file.filename });
      setStatus("success");
      setPercent(100);
      setMessage(
        formatSuccessMessage({
          platform: target.length > 1 ? `${target.length} enlaces` : detectPlatform(target[0]),
          filename: file.filename,
          size: file.size,
        }),
      );
      vibrateSuccess();
    } catch (error) {
      fail(error instanceof Error ? error.message : "No se pudo descargar.");
    }
  }

  async function handlePasteAndDownload() {
    if (busy) {
      return;
    }

    setStatus("working");
    setMessage("Leyendo el portapapeles...");

    try {
      const text = await readClipboardText();
      await downloadFromText(text);
    } catch {
      fail("No pude leer el portapapeles. Copia el enlace y toca otra vez.");
    }
  }

  async function handleInstall() {
    if (!installEvent) {
      return;
    }
    await installEvent.prompt();
    setInstallEvent(null);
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

  const buttonLabel =
    status === "working"
      ? percent != null
        ? `${percent}%`
        : "Bajando"
      : status === "success"
        ? "Listo"
        : "Pegar y descargar";

  return (
    <main className="relative flex min-h-dvh flex-col items-center justify-center overflow-hidden bg-void px-6 py-10 text-ink">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_center,rgba(255,61,110,0.16),transparent_42%)]" />
      <Suspense fallback={null}>
        <PulseScene status={status} />
      </Suspense>

      <header className="relative z-10 mb-12 text-center">
        <img
          src="/logo.png"
          alt="Al Toque"
          className="mx-auto h-auto w-[min(86vw,22rem)] sm:w-[26rem]"
        />
        <p className="mt-3 text-base text-mute">Un toque. El reel queda tuyo.</p>
      </header>

      <button
        type="button"
        onClick={handlePasteAndDownload}
        disabled={busy}
        aria-busy={busy}
        aria-label={status === "working" ? "Bajando" : buttonLabel}
        data-status={status}
        className={`paste-btn relative z-10 grid h-44 w-44 place-items-center rounded-full text-center font-display text-xl leading-tight text-void transition-transform duration-150 ease-out hover:scale-[1.03] active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ink focus-visible:ring-offset-4 focus-visible:ring-offset-void disabled:cursor-wait sm:h-52 sm:w-52 sm:text-2xl ${
          status === "success"
            ? "bg-ok"
            : status === "error"
              ? "bg-warn"
              : "bg-pulse"
        }`}
      >
        {status === "working" ? (
          <span className="flex flex-col items-center gap-2">
            <span className="h-8 w-8 animate-spin rounded-full border-2 border-void/20 border-t-void" />
            {percent != null ? `${percent}%` : "Bajando"}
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

      <p
        className={`relative z-10 mt-8 min-h-6 max-w-sm text-center text-sm ${
          status === "error" ? "text-warn" : status === "success" ? "text-ok" : "text-mute"
        }`}
        role="status"
      >
        {message}
      </p>

      {status === "success" && lastFile ? (
        <button
          type="button"
          onClick={handleShareFile}
          className="relative z-10 mt-3 text-sm text-mute underline decoration-mute/50 underline-offset-2"
        >
          Compartir archivo
        </button>
      ) : null}

      <footer className="relative z-10 mt-auto max-w-md pt-12 text-center text-xs leading-5 text-mute">
        Contenido publico de TikTok, Instagram, Facebook, X, Threads, Shorts, Pinterest,
        Reddit, Vimeo y Bluesky. Descarga lo que tengas derecho a guardar.
        {installEvent ? (
          <>
            {" "}
            <button
              type="button"
              onClick={handleInstall}
              className="underline decoration-mute/50 underline-offset-2"
            >
              Agregar a inicio
            </button>
          </>
        ) : null}
      </footer>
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
