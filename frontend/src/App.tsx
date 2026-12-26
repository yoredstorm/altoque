import { useState, type FormEvent } from "react";
import { requestDownload, triggerBrowserDownload } from "./lib/download";
import { extractUrlFromText } from "./lib/extractUrl";

type Status = "idle" | "working" | "success" | "error";

export default function App() {
  const [status, setStatus] = useState<Status>("idle");
  const [message, setMessage] = useState("Copia el enlace y toca el boton.");
  const [needsPaste, setNeedsPaste] = useState(false);
  const [manualUrl, setManualUrl] = useState("");

  const busy = status === "working";

  async function downloadFromText(raw: string) {
    const url = extractUrlFromText(raw);
    if (!url) {
      setNeedsPaste(true);
      setStatus("error");
      setMessage("No hay un enlace https en el portapapeles.");
      return;
    }

    setStatus("working");
    setMessage("Descargando...");

    try {
      const file = await requestDownload(url);
      triggerBrowserDownload(file.blob, file.filename);
      setStatus("success");
      setMessage("Listo. Revisa tus descargas.");
      setNeedsPaste(false);
    } catch (error) {
      setStatus("error");
      setMessage(error instanceof Error ? error.message : "No se pudo descargar.");
    }
  }

  async function handlePasteAndDownload() {
    if (busy) {
      return;
    }

    setStatus("working");
    setMessage("Leyendo el portapapeles...");

    try {
      const text = await navigator.clipboard.readText();
      await downloadFromText(text);
    } catch {
      setNeedsPaste(true);
      setStatus("idle");
      setMessage("Pega el enlace para continuar.");
    }
  }

  async function handleManualSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) {
      return;
    }
    await downloadFromText(manualUrl);
  }

  return (
    <main className="relative flex min-h-dvh flex-col items-center justify-center overflow-hidden bg-void px-6 py-10 text-ink">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_center,rgba(255,61,110,0.16),transparent_42%)]" />

      <header className="relative z-10 mb-12 text-center">
        <p className="font-display text-5xl tracking-tight text-ink sm:text-6xl">Al Toque</p>
        <p className="mt-3 text-base text-mute">Un toque. El reel queda tuyo.</p>
      </header>

      <button
        type="button"
        onClick={handlePasteAndDownload}
        disabled={busy}
        aria-busy={busy}
        aria-label="Pegar y descargar"
        className="paste-btn relative z-10 grid h-44 w-44 place-items-center rounded-full bg-pulse text-center font-display text-xl leading-tight text-void shadow-[0_0_0_10px_rgba(255,61,110,0.16)] transition-transform duration-150 ease-out hover:scale-[1.03] active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ink focus-visible:ring-offset-4 focus-visible:ring-offset-void disabled:cursor-wait disabled:opacity-90 sm:h-52 sm:w-52 sm:text-2xl"
      >
        {busy ? (
          <span className="flex flex-col items-center gap-3">
            <span className="h-8 w-8 animate-spin rounded-full border-2 border-void/20 border-t-void" />
            Bajando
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
        className={`relative z-10 mt-8 min-h-6 text-center text-sm ${
          status === "error" ? "text-warn" : status === "success" ? "text-ok" : "text-mute"
        }`}
        role="status"
      >
        {message}
      </p>

      {needsPaste ? (
        <form
          onSubmit={handleManualSubmit}
          className="relative z-10 mt-6 flex w-full max-w-sm flex-col gap-3"
        >
          <label htmlFor="paste-url" className="text-sm text-mute">
            Pega el enlace
          </label>
          <input
            id="paste-url"
            name="url"
            type="url"
            inputMode="url"
            autoComplete="off"
            value={manualUrl}
            onChange={(event) => setManualUrl(event.target.value)}
            placeholder="https://"
            className="min-h-11 rounded-2xl border border-white/10 bg-black/40 px-4 text-base text-ink outline-none focus-visible:ring-2 focus-visible:ring-pulse"
          />
          <button
            type="submit"
            disabled={busy}
            className="min-h-11 rounded-2xl bg-ink px-4 font-medium text-void transition-transform duration-150 active:scale-[0.97] disabled:opacity-70"
          >
            Descargar
          </button>
        </form>
      ) : null}

      <footer className="relative z-10 mt-auto max-w-md pt-12 text-center text-xs leading-5 text-mute">
        Solo contenido publico de TikTok, Instagram, Facebook, X y Threads. Descarga lo que
        tengas derecho a guardar. Los posts privados o con login pueden fallar.
      </footer>
    </main>
  );
}
