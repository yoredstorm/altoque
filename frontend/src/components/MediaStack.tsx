import { useCallback, type CSSProperties } from "react";
import type { DownloadPart } from "../lib/download";

function ArtPreview({ item, controls = false }: { item: DownloadPart; controls?: boolean }) {
  const attach = useCallback(
    (element: HTMLImageElement | HTMLVideoElement | HTMLAudioElement | null) => {
      if (!element || !item.blob) return;
      const url = URL.createObjectURL(item.blob);
      element.src = !controls && element.tagName === "VIDEO" ? url + "#t=0.1" : url;
      return () => URL.revokeObjectURL(url);
    },
    [item.blob, controls],
  );

  if (item.poster && (!controls || !item.blob))
    return <img className="media-preview" src={item.poster} alt="" />;
  if (item.blob && item.type.startsWith("image/"))
    return <img className="media-preview" ref={attach} alt="" />;
  if (item.blob && item.type.startsWith("video/"))
    return <video className="media-preview" ref={attach} muted playsInline preload="metadata" />;
  return null;
}

type Props = {
  items?: DownloadPart[];
  count?: number;
  busy?: boolean;
  percent?: number | null;
  partial?: boolean;
  missing?: number[];
  onOpen?: (index: number) => void;
};

function developValue(busy: boolean | undefined, percent: number | null | undefined, ready: boolean) {
  if (ready) return 100;
  if (!busy) return 0;
  if (percent == null) return 18;
  return Math.min(100, Math.max(0, percent));
}

export default function MediaStack({
  items = [],
  count = 0,
  busy,
  percent,
  partial,
  missing = [],
  onOpen,
}: Props) {
  const first = items[0];
  const audio = first?.type.startsWith("audio/");
  const playable = first?.type.startsWith("video/");
  const picture = first?.type.startsWith("image/");
  const ready = Boolean(!busy && items.length);
  const developing = Boolean(busy);
  const indeterminate = Boolean(busy && percent == null);
  const artwork = (
    <>
      <span className="print print-left" data-item={items[1] ? 1 : undefined}>
        <span className="print-emulsion">{items[1] && <ArtPreview item={items[1]} />}</span>
      </span>
      <span
        className={`print print-right${!items[2] && missing.length ? " print-missing" : ""}`}
        data-item={items[2] ? 2 : undefined}
      >
        <span className="print-emulsion">
          {items[2] ? (
            <ArtPreview item={items[2]} />
          ) : missing.length ? (
            <span className="missing-art">!</span>
          ) : null}
        </span>
      </span>
      <span className={`print print-reel${audio ? " print-audio" : ""}`}>
        <span className="print-emulsion">
          {first && <ArtPreview item={first} />}
          {audio ? (
            <span className="audio-mark">
              {[15, 35, 58, 32, 72, 44, 22].map((h, i) => (
                <i key={i} style={{ height: h + "%" }} />
              ))}
            </span>
          ) : picture ? null : (
            <span className="play-mark" />
          )}
          {count > 1 && <span className="stack-count">×{count}</span>}
          {busy && percent != null && <span className="art-progress">{Math.round(percent)}%</span>}
          {!audio && !picture && <span className="film-track" />}
          {first && !busy && (
            <span className="art-type">
              {audio ? "Audio" : playable ? "Video" : picture ? "Foto" : "Archivo"}
            </span>
          )}
        </span>
      </span>
      <span className="save-mark" />
    </>
  );
  const stackProps = {
    "data-partial": Boolean(partial),
    "data-ready": ready,
    "data-developing": developing,
    "data-indeterminate": indeterminate,
    style: { "--develop": developValue(busy, percent, ready) } as CSSProperties,
  };
  if (onOpen)
    return (
      <button
        className="media-stack media-stack-active"
        type="button"
        {...stackProps}
        aria-label={busy ? "Ver cola de descargas" : "Abrir vista previa"}
        onClick={(event) =>
          onOpen(
            Number((event.target as Element).closest("[data-item]")?.getAttribute("data-item") ?? 0),
          )
        }
      >
        {artwork}
        <span className="art-caption">{busy ? "Ver descargas" : "Toca para visualizar"}</span>
      </button>
    );
  return (
    <div className="media-stack" aria-hidden="true" {...stackProps}>
      {artwork}
    </div>
  );
}
