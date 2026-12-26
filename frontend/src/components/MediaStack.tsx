import { useCallback } from "react";
import type { DownloadPart } from "../lib/download";

function hasPreview(item: DownloadPart | undefined): boolean {
  return Boolean(item && (item.poster || item.blob));
}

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

function IdlePhoto() {
  return (
    <span className="idle-art idle-photo" aria-hidden="true">
      <span className="idle-sun" />
      <span className="idle-hill idle-hill-back" />
      <span className="idle-hill idle-hill-front" />
    </span>
  );
}

function IdleVideo() {
  return (
    <span className="idle-art idle-video" aria-hidden="true">
      <span className="idle-video-glow" />
      <span className="play-mark" />
      <span className="film-track" />
    </span>
  );
}

function IdleMusic() {
  return (
    <span className="idle-art idle-music" aria-hidden="true">
      {[28, 52, 78, 44, 66, 36, 58].map((h, i) => (
        <i key={i} style={{ height: h + "%" }} />
      ))}
    </span>
  );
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
  const previewReady = items.some((item) => hasPreview(item));
  const ready = Boolean(!busy && items.length);
  const artwork = (
    <>
      <span className="print print-left" data-item={items[1] ? 1 : undefined}>
        <span className="print-emulsion">
          {!hasPreview(items[1]) && <IdlePhoto />}
          {items[1] && <ArtPreview item={items[1]} />}
        </span>
      </span>
      <span
        className={`print print-right${!items[2] && missing.length ? " print-missing" : ""}`}
        data-item={items[2] ? 2 : undefined}
      >
        <span className="print-emulsion">
          {items[2] && hasPreview(items[2]) ? (
            <ArtPreview item={items[2]} />
          ) : missing.length ? (
            <span className="missing-art">!</span>
          ) : (
            <IdleMusic />
          )}
        </span>
      </span>
      <span className={`print print-reel${audio ? " print-audio" : ""}`}>
        <span className="print-emulsion">
          {!hasPreview(first) && (audio ? <IdleMusic /> : <IdleVideo />)}
          {first && <ArtPreview item={first} />}
          {audio && hasPreview(first) ? (
            <span className="audio-mark">
              {[15, 35, 58, 32, 72, 44, 22].map((h, i) => (
                <i key={i} style={{ height: h + "%" }} />
              ))}
            </span>
          ) : !audio && !picture && hasPreview(first) ? (
            <span className="play-mark" />
          ) : null}
          {count > 1 && <span className="stack-count">×{count}</span>}
          {busy && percent != null && <span className="art-progress">{Math.round(percent)}%</span>}
          {hasPreview(first) && !audio && !picture && <span className="film-track" />}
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
    "data-preview": previewReady,
    "data-developing": Boolean(busy && !previewReady),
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
