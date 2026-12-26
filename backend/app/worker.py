from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from app.downloader import DownloadError, download_media
from app.logging_config import configure_logging

EventSink = Callable[[dict], None]
PROGRESS_INTERVAL_SECONDS = 0.2
logger = logging.getLogger("altoque.worker")


def _host(url: str) -> str:
    return (urlparse(url).hostname or "desconocido").lower()


def _error_chain(exc: BaseException) -> str:
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        parts.append(f"{type(current).__name__}: {current}")
        current = current.__cause__ or current.__context__
    return " <- ".join(parts)


def run_worker(url: str, dest: Path, max_bytes: int, emit: EventSink) -> int:
    host = _host(url)
    last_message: str | None = None
    last_percent: int | None = None
    last_emit = 0.0
    logger.info("worker.start host=%s", host)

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
        indices = json.loads(os.environ.get("ALTOQUE_RETRY", "null"))
        mode = os.environ.get("ALTOQUE_MODE", "auto")
        if indices:
            from app.image_fallback import download_public_images
            result = download_public_images(url, dest, max_bytes, retry_indices=indices)
        elif mode != "auto":
            result = download_media(url, dest, max_bytes, progress=progress, mode=mode)
        else:
            result = download_media(url, dest, max_bytes, progress=progress)
    except DownloadError as exc:
        logger.error(
            "worker.error host=%s code=%s message=%s detail=%s",
            host,
            exc.code,
            exc.message,
            _error_chain(exc),
        )
        emit({"type": "error", "code": exc.code, "message": exc.message})
        return 1
    except Exception:
        logger.exception("worker.unexpected_error host=%s", host)
        emit(
            {
                "type": "error",
                "code": "DOWNLOAD_FAILED",
                "message": "No se pudo descargar este enlace.",
            }
        )
        return 1

    logger.info(
        "worker.ready host=%s filename=%s media_type=%s",
        host,
        result.filename,
        result.media_type,
    )
    emit(
        {
            "type": "result",
            "path": str(result.path),
            "filename": result.filename,
            "media_type": result.media_type,
            "partial": result.partial,
            "missing": result.missing,
            "note": result.note,
            "files_recovered": result.files_recovered,
            "files_total": result.files_total,
            "files": [
                {
                    "path": str(artifact.path),
                    "filename": artifact.filename,
                    "media_type": artifact.media_type,
                }
                for artifact in result.artifacts()
            ],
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
    configure_logging()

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
