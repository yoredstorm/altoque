import { useCallback, useEffect, useRef, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { triggerBrowserDownload, type DownloadPart, type JobHandle } from "../lib/download";
import { formatBytes } from "../lib/feedback";
import { isNativeApp } from "../lib/native";
import { AltoqueDownloader } from "../plugins/altoqueDownloader";
import { Transfer } from "./Transfer";

function NativeRelay({ close }: { close: () => void }) {
  const [link, setLink] = useState("");
  const [seconds, setSeconds] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [status, setStatus] = useState("Generando…");
  useEffect(() => {
    let cancelled = false;
    void AltoqueDownloader.startRelay()
      .then((result) => {
        if (cancelled) {
          void AltoqueDownloader.stopRelay().catch(() => undefined);
          return;
        }
        setLink(result.url);
        setSeconds(result.seconds);
        setRemaining(result.seconds);
        setStatus("Misma Wi-Fi");
      })
      .catch((error) => {
        if (!cancelled) setStatus(error instanceof Error ? error.message : "QR no disponible");
      });
    return () => {
      cancelled = true;
      void AltoqueDownloader.stopRelay().catch(() => undefined);
    };
  }, []);
  useEffect(() => {
    if (!link || seconds <= 0) return;
    const end = Date.now() + seconds * 1000;
    const tick = () => setRemaining(Math.max(0, Math.ceil((end - Date.now()) / 1000)));
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [link, seconds]);
  return (
    <div className="transfer relay-panel">
      {link && remaining > 0 ? (
        <div className="transfer-print">
          <QRCodeSVG
            value={link}
            marginSize={4}
            size={172}
            bgColor="#f3efe6"
            fgColor="#1c1612"
            title="Escanea para descargar en otro dispositivo"
          />
          <small>
            {status} · caduca en {remaining} s
          </small>
        </div>
      ) : (
        <small role="status">{link ? "QR caducado" : status}</small>
      )}
      {!link && status !== "Generando…" && (
        <button className="text-btn" onClick={close}>
          Cerrar
        </button>
      )}
      {link && (
        <button className="text-btn" onClick={close}>
          Cerrar QR
        </button>
      )}
    </div>
  );
}

function shareable(parts: DownloadPart[]): boolean {
  if (!parts.length || parts.some((p) => !p.blob)) return false;
  try {
    return typeof navigator.share === "function" && !!navigator.canShare?.({ files: toFiles(parts) });
  } catch {
    return false;
  }
}

function toFiles(parts: DownloadPart[]) {
  return parts.flatMap((p) => (p.blob ? [new File([p.blob], p.filename, { type: p.type })] : []));
}

function MediaContent({
  item,
  zoom,
  onDetails,
}: {
  item: DownloadPart;
  zoom: number;
  onDetails: (v: string) => void;
}) {
  const attach = useCallback(
    (el: HTMLImageElement | HTMLVideoElement | HTMLAudioElement | null) => {
      if (!el || !item.blob) return;
      const url = URL.createObjectURL(item.blob);
      el.src = url;
      return () => URL.revokeObjectURL(url);
    },
    [item.blob],
  );
  const [error, setError] = useState(false);
  function duration(value: number) {
    return Number.isFinite(value)
      ? `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, "0")}`
      : "";
  }
  if (error)
    return (
      <p className="viewer-placeholder">
        El formato no se puede reproducir en este navegador. Puedes guardar el archivo.
      </p>
    );
  if (item.blob && item.type.startsWith("image/"))
    return (
      <img
        className="viewer-photo"
        ref={attach}
        style={zoom > 1 ? { width: zoom * 100 + "%", maxWidth: "none", maxHeight: "none" } : undefined}
        alt={item.filename}
        onLoad={(e) => onDetails(`${e.currentTarget.naturalWidth} × ${e.currentTarget.naturalHeight}`)}
        onError={() => setError(true)}
      />
    );
  if (item.blob && item.type.startsWith("video/"))
    return (
      <video
        className="viewer-video"
        controls
        playsInline
        ref={attach}
        preload="metadata"
        poster={item.poster}
        onLoadedMetadata={(e) => {
          const v = e.currentTarget;
          onDetails(
            [v.videoWidth && `${v.videoWidth} × ${v.videoHeight}`, duration(v.duration)]
              .filter(Boolean)
              .join(" · "),
          );
        }}
        onError={() => setError(true)}
      />
    );
  if (item.blob && item.type.startsWith("audio/"))
    return (
      <div className="viewer-audio">
        <span aria-hidden="true" className="audio-mark">
          {[15, 35, 58, 32, 72, 44, 22].map((h, i) => (
            <i key={i} style={{ height: h + "%" }} />
          ))}
        </span>
        <audio
          controls
          ref={attach}
          preload="metadata"
          onLoadedMetadata={(e) => onDetails(duration(e.currentTarget.duration))}
          onError={() => setError(true)}
        />
      </div>
    );
  if (item.poster)
    return <img className="viewer-photo" src={item.poster} alt={"Miniatura de " + item.filename} />;
  return <p className="viewer-placeholder">Vista previa no disponible para este archivo.</p>;
}

type Common = { close: () => void };
function useDialog() {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = dialog.current;
    if (el && !el.open) el.showModal();
    return () => {
      if (el?.open) el.close();
    };
  }, []);
  return dialog;
}

export function QueueViewer({
  active,
  waiting,
  percent,
  close,
}: Common & { active: string; waiting: string[]; percent: number | null }) {
  const dialog = useDialog();
  return (
    <dialog
      className="media-dialog queue-dialog"
      ref={dialog}
      aria-label="Descargas en curso"
      onCancel={close}
    >
      <header className="viewer-header">
        <strong>Descargas</strong>
        <button className="viewer-close" onClick={close} aria-label="Cerrar">
          ×
        </button>
      </header>
      <ol className="viewer-queue">
        <li>
          <strong>{active}</strong>
          <small>{percent == null ? "Procesando…" : `${Math.round(percent)}%`}</small>
        </li>
        {waiting.map((platform, i) => (
          <li key={i}>
            <span>{platform}</span>
            <small>En espera</small>
          </li>
        ))}
      </ol>
    </dialog>
  );
}

export default function MediaViewer({
  items,
  initialIndex = 0,
  missing,
  partial,
  retry,
  transfer,
  close,
}: Common & {
  items: DownloadPart[];
  initialIndex?: number;
  missing: number[];
  partial: boolean;
  retry?: () => void;
  transfer?: JobHandle;
}) {
  const dialog = useDialog();
  const [index, setIndex] = useState(() => Math.max(0, Math.min(items.length - 1, initialIndex)));
  const [selected, setSelected] = useState<number[]>([]);
  const [details, setDetails] = useState("");
  const [zoom, setZoom] = useState(1);
  const [message, setMessage] = useState("");
  const [relayOpen, setRelayOpen] = useState(false);
  const native = isNativeApp();
  const touch = useRef<{ x: number; y: number; distance?: number; zoom: number } | null>(null);
  const item = items[index];
  const selectedParts = selected.map((i) => items[i]).filter(Boolean);
  function go(i: number) {
    if (i < 0 || i >= items.length || i === index) return;
    setIndex(i);
    setDetails("");
    setZoom(1);
    setMessage("");
  }
  async function share(parts: DownloadPart[]) {
    try {
      await navigator.share({
        files: toFiles(parts),
        title: parts.length === 1 ? parts[0].filename : "Al Toque",
      });
    } catch (err) {
      if (!(err instanceof Error && err.name === "AbortError"))
        setMessage("No se pudieron compartir los archivos.");
    }
  }
  function save(parts: DownloadPart[]) {
    for (const p of parts) if (p.blob) triggerBrowserDownload(p.blob, p.filename);
    setMessage("Descarga solicitada. Revisa las descargas del navegador.");
  }
  if (!item) return null;
  const localImage = !!item.blob && item.type.startsWith("image/");
  const hasSelection = selected.length > 0;
  const target = hasSelection ? selectedParts : [item];
  return (
    <dialog
      className="media-dialog"
      ref={dialog}
      aria-label="Vista previa multimedia"
      onCancel={close}
      onKeyDown={(e) => {
        if (e.target instanceof HTMLMediaElement) return;
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          go(index - 1);
        }
        if (e.key === "ArrowRight") {
          e.preventDefault();
          go(index + 1);
        }
      }}
    >
      <header className="viewer-header">
        <strong>{items.length > 1 ? `${index + 1} de ${items.length} archivos` : "Vista previa"}</strong>
        <button className="viewer-close" onClick={close} aria-label="Cerrar visor">
          ×
        </button>
      </header>
      <div
        className={`viewer-stage${zoom > 1 ? " zoomed" : ""}`}
        onTouchStart={(e) => {
          const a = e.touches[0],
            b = e.touches[1];
          touch.current = {
            x: a.clientX,
            y: a.clientY,
            zoom,
            distance: b ? Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) : undefined,
          };
        }}
        onTouchMove={(e) => {
          const start = touch.current,
            a = e.touches[0],
            b = e.touches[1];
          if (localImage && start?.distance && b) {
            setZoom(
              Math.max(
                1,
                Math.min(
                  3,
                  (start.zoom * Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY)) /
                    start.distance,
                ),
              ),
            );
          }
        }}
        onTouchEnd={(e) => {
          const start = touch.current;
          touch.current = null;
          if (
            !start ||
            start.distance ||
            zoom > 1 ||
            !e.changedTouches.length ||
            e.target instanceof HTMLMediaElement
          )
            return;
          const end = e.changedTouches[0],
            dx = end.clientX - start.x;
          if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(end.clientY - start.y) * 1.5)
            go(index + (dx < 0 ? 1 : -1));
        }}
      >
        <MediaContent key={index} item={item} zoom={zoom} onDetails={setDetails} />
      </div>
      {items.length > 1 && (
        <nav className="viewer-nav" aria-label="Navegar archivos">
          <button disabled={index === 0} onClick={() => go(index - 1)} aria-label="Anterior">
            ‹
          </button>
          <div className="viewer-dots">
            {items.map((_, i) => (
              <button
                key={i}
                className={i === index ? "current" : ""}
                aria-label={`Ver archivo ${i + 1}`}
                aria-current={i === index ? "true" : undefined}
                onClick={() => go(i)}
              />
            ))}
          </div>
          <button
            disabled={index === items.length - 1}
            onClick={() => go(index + 1)}
            aria-label="Siguiente"
          >
            ›
          </button>
        </nav>
      )}
      <div className="viewer-info">
        <strong title={item.filename}>{item.filename}</strong>
        <small>
          {[item.filename.split(".").pop()?.toUpperCase(), formatBytes(item.size), details]
            .filter(Boolean)
            .join(" · ")}
        </small>
        {!item.blob && (
          <small>
            {isNativeApp()
              ? "Archivo guardado en tu dispositivo. Aquí solo se muestra la información o miniatura."
              : "Archivo entregado al navegador. Aquí solo se muestra la información o miniatura."}
          </small>
        )}
      </div>
      {relayOpen && native && <NativeRelay close={() => setRelayOpen(false)} />}
      {partial && (
        <div className="viewer-partial">
          <span>
            {missing.length
              ? `Fotos faltantes: ${missing.join(", ")}`
              : "Recuperación parcial. No se conocen todas las posiciones."}
          </span>
          {retry && (
            <button className="text-btn" onClick={retry}>
              Recuperar faltantes
            </button>
          )}
        </div>
      )}
      <div className="viewer-actions">
        {localImage && (
          <button onClick={() => setZoom((v) => (v > 1 ? 1 : 2))}>
            {zoom > 1 ? "Reducir" : "Ampliar"}
          </button>
        )}
        {items.length > 1 && item.blob && (
          <button
            aria-pressed={selected.includes(index)}
            onClick={() =>
              setSelected((v) => (v.includes(index) ? v.filter((n) => n !== index) : [...v, index]))
            }
          >
            {selected.includes(index) ? "Quitar selección" : "Seleccionar"}
          </button>
        )}
        {items.length > 1 && items.some((p) => p.blob) && (
          <button
            onClick={() =>
              setSelected((v) => (v.length ? [] : items.flatMap((p, i) => (p.blob ? [i] : []))))
            }
          >
            {hasSelection ? `Limpiar (${selected.length})` : "Seleccionar disponibles"}
          </button>
        )}
        {target.every((p) => p.blob) && (
          <button onClick={() => save(target)}>
            Guardar{hasSelection ? ` (${selected.length})` : ""}
          </button>
        )}
        {shareable(target) && (
          <button onClick={() => void share(target)}>
            Compartir{hasSelection ? ` (${selected.length})` : ""}
          </button>
        )}
        {native && (
          <button onClick={() => setRelayOpen((value) => !value)}>
            {relayOpen ? "Ocultar QR" : "Compartir por QR"}
          </button>
        )}
      </div>
      {transfer && <Transfer key={transfer.id} job={transfer} />}
      {message && <small role="status">{message}</small>}
    </dialog>
  );
}
