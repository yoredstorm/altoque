from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

from app.downloader import DownloadError, download_media

EventSink = Callable[[dict], None]
PROGRESS_INTERVAL_SECONDS = 0.2


def run_worker(url: str, dest: Path, max_bytes: int, emit: EventSink) -> int:
    last_message: str | None = None
    last_percent: int | None = None
    last_emit = 0.0

    def progress(message: str, percent: int | None) -> None:
        nonlocal last_message, last_percent, last_emit
        now = time.monotonic()
        if message == last_message and percent == last_percent:
            return
        if message == last_message and now - last_emit < PROGRESS_INTERVAL_SECONDS:
            return
        last_message = message
        last_percent = percent
        last_emit = now
        emit({"type": "progress", "message": message, "percent": percent})

    try:
        result = download_media(url, dest, max_bytes, progress=progress)
    except DownloadError as exc:
        emit({"type": "error", "code": exc.code, "message": exc.message})
        return 1
    except Exception:
        emit(
            {
                "type": "error",
                "code": "DOWNLOAD_FAILED",
                "message": "No se pudo descargar este enlace.",
            }
        )
        return 1

    emit(
        {
            "type": "result",
            "path": str(result.path),
            "filename": result.filename,
            "media_type": result.media_type,
            "partial": result.partial,
            "note": result.note,
        }
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    protocol = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)

    def emit(payload: dict) -> None:
        try:
            protocol.write(json.dumps(payload, ensure_ascii=False) + "\n")
            protocol.flush()
        except OSError:
            pass

    # Anything printed by libraries goes to stderr (the parent log), never to the protocol pipe.
    try:
        os.dup2(2, 1)
    except OSError:
        pass

    try:
        if len(args) != 3:
            emit(
                {
                    "type": "error",
                    "code": "DOWNLOAD_FAILED",
                    "message": "Solicitud de descarga invalida.",
                }
            )
            return 2
        try:
            max_bytes = int(args[2])
        except ValueError:
            emit(
                {
                    "type": "error",
                    "code": "DOWNLOAD_FAILED",
                    "message": "Solicitud de descarga invalida.",
                }
            )
            return 2
        return run_worker(args[0], Path(args[1]), max_bytes, emit)
    finally:
        try:
            protocol.close()
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
