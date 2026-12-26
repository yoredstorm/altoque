import { useEffect, useState } from "react";
import { requestDownload, triggerBrowserDownload } from "./lib/download";
import { extractUrlFromText } from "./lib/extractUrl";
import { detectPlatform, formatSuccessMessage } from "./lib/feedback";
import { vibrateError, vibrateSuccess } from "./lib/haptics";

type Status = "idle" | "working" | "success" | "error";

const RESET_MS = 2200;
const IDLE_MESSAGE = "Copia el enlace y toca el boton.";

async function readClipboardText(): Promise<string> {
  if (!navigator.clipboard?.readText) {
    throw new Error("clipboard unavailable");
  }
  return navigator.clipboard.readText();
}

export default function App() {
  const [status, setStatus] = useState<Status>("idle");
  const [message, setMessage] = useState(IDLE_MESSAGE);
  const [installEvent, setInstallEvent] = useState<BeforeInstallPromptEvent | null>(null);

  const busy = status === "working";

  useEffect(() => {
    if (status !== "success" && status !== "error") {
      return;
    }
    const timer = window.setTimeout(() => {
      setStatus("idle");
      setMessage(IDLE_MESSAGE);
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

  function fail(nextMessage: string) {
    setStatus("error");
    setMessage(nextMessage);
    vibrateError();
  }

  async function downloadFromText(raw: string) {
    const url = extractUrlFromText(raw);
    if (!url) {
      fail("No hay un enlace https en el portapapeles.");
      return;
    }

    setStatus("working");
    setMessage("Descargando...");

    try {
      const file = await requestDownload(url);
      triggerBrowserDownload(file.blob, file.filename);
      setStatus("success");
      setMessage(
        formatSuccessMessage({
          platform: detectPlatform(url),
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

  const buttonLabel =
    status === "working" ? "Bajando" : status === "success" ? "Listo" : "Pegar y descargar";

  return (
    <main className="relative flex min-h-dvh flex-col items-center justify-center overflow-hidden bg-void px-6 py-10 text-ink">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_center,rgba(255,61,110,0.16),transparent_42%)]" />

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
        aria-label={buttonLabel}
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
          <span className="flex flex-col items-center gap-3">
            <span className="h-8 w-8 animate-spin rounded-full border-2 border-void/20 border-t-void" />
            Bajando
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

      <footer className="relative z-10 mt-auto max-w-md pt-12 text-center text-xs leading-5 text-mute">
        Solo contenido publico de TikTok, Instagram, Facebook, X y Threads. Descarga lo que
        tengas derecho a guardar. Los posts privados o con login pueden fallar.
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
