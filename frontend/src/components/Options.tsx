import { useEffect, useRef } from "react";
import type { Mode } from "../lib/download";

export default function Options({ choose, close }: { choose: (mode: Mode) => void; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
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
      </div>
      <small>Según disponibilidad en la publicación.</small>
      <button type="button" className="text-btn" onClick={close}>
        Cancelar
      </button>
    </dialog>
  );
}
