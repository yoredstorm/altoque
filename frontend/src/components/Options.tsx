import { useEffect, useRef, useState } from "react";
import type { Mode } from "../lib/download";
import { isNativeApp } from "../lib/native";
import { AltoqueDownloader } from "../plugins/altoqueDownloader";

export default function Options({ choose, close }: { choose: (mode: Mode) => void; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const native = isNativeApp();
  const [bubble, setBubble] = useState(false);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  useEffect(() => {
    if (!native) return;
    let active = true;
    const refresh = () => {
      void AltoqueDownloader.isBubbleEnabled()
        .then((result) => {
          if (active) setBubble(result.enabled);
        })
        .catch(() => undefined);
    };
    refresh();
    window.addEventListener("focus", refresh);
    return () => {
      active = false;
      window.removeEventListener("focus", refresh);
    };
  }, [native]);
  return (
    <dialog className="options" ref={dialog} onCancel={close} aria-label="Opciones de descarga">
      <strong>Pegar y descargar</strong>
      <div className="options-sheet">
        <button type="button" onClick={() => choose("auto")}>
          Original · video o foto
        </button>
        <button type="button" onClick={() => choose("compact")}>
          Video · hasta 720p
        </button>
        <button type="button" onClick={() => choose("audio")}>
          Solo audio · M4A
        </button>
        {native && (
          <>
            <button type="button" onClick={() => choose("photos")}>
              Solo fotos · carrusel
            </button>
            <button type="button" onClick={() => choose("frame")}>
              Portada · JPG
            </button>
            <button type="button" onClick={() => choose("gif")}>
              GIF · primeros 6 s
            </button>
          </>
        )}
      </div>
      {native && (
        <button
          type="button"
          className="text-btn"
          onClick={() => void AltoqueDownloader.openOverlaySettings().catch(() => undefined)}
        >
          {bubble ? "Burbuja flotante · activada" : "Activar burbuja flotante"}
        </button>
      )}
      <small>Según disponibilidad en la publicación.</small>
      <button type="button" className="text-btn" onClick={close}>
        Cancelar
      </button>
    </dialog>
  );
}
