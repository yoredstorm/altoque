from __future__ import annotations

import logging
import mimetypes
import shutil
import threading
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.adapters import platform_name
from app.config import settings
from app.filenames import safe_download_name
from app.media import needs_transcode, probe_media, transcode_to_mp4

ProgressFn = Callable[[str, int | None], None]
logger = logging.getLogger("altoque.downloader")
ytdlp_logger = logging.getLogger("altoque.ytdlp")

# Prefer the best H.264 video plus AAC/M4A audio so the merged MP4 needs no transcode.
# TikTok labels its codecs as h264/h265 (not avc1), so match both names.
FORMAT_SELECTOR = (
    "bv*[vcodec~='^(avc|h264)']+ba[acodec~='^(aac|mp4a)']"
    "/b[ext=mp4][vcodec~='^(avc|h264)'][acodec~='^(aac|mp4a)']"
    "/bv*[vcodec~='^(avc|h264)']+ba"
    "/b[vcodec~='^(avc|h264)']"
    "/b[ext=mp4]/b"
)

MEDIA_EXTENSIONS = {
    ".mp4",
    ".webm",
    ".mkv",
    ".mov",
    ".m4a",
    ".mp3",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
}

PRIVATE_HINTS = (
    "login",
    "private",
    "cookies",
    "sign in",
    "signin",
    "not available",
    "restricted",
    "confirm your age",
    "only available",
)
BLOCKED_HINTS = (
    "not a bot",
    "captcha",
    "too many requests",
    "http error 429",
    "http error 403",
    "rate limit",
    "video unavailable",
    "this content isn't available",
    "this content isn’t available",
    "not available on this app",
    "failed to extract any player response",
    "requested format is not available",
    "unable to extract",
    "no player url available",
    "unable to download webpage",
    "sign in to confirm",
)
RATE_LIMIT_HINTS = (
    "http error 429",
    "too many requests",
    "rate limit",
    "rate-limited",
    "rate limited",
)
YOUTUBE_ALT_CLIENTS = ["web_embedded", "tv_simply", "android_vr", "mweb"]
YOUTUBE_ATTEMPTS: tuple[tuple[str, dict], ...] = (
    ("default", {}),
    ("ipv4", {"source_address": "0.0.0.0"}),
    (
        "alt-clients-ipv4",
        {
            "source_address": "0.0.0.0",
            "extractor_args": {"youtube": {"player_client": list(YOUTUBE_ALT_CLIENTS)}},
        },
    ),
    (
        "web_embedded-no-webpage",
        {
            "source_address": "0.0.0.0",
            "extractor_args": {
                "youtube": {
                    "player_skip": ["webpage"],
                    "player_client": ["web_embedded"],
                }
            },
        },
    ),
)
YOUTUBE_FALLBACK_HINTS = (
    *BLOCKED_HINTS,
    "forbidden",
    "player response",
)
RATE_LIMIT_MESSAGE = (
    "YouTube limito temporalmente las descargas desde este servidor (HTTP 429). "
    "Espera unos minutos antes de reintentar."
)


class _AttemptLogger:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def debug(self, message: str) -> None:
        ytdlp_logger.debug(message)

    def info(self, message: str) -> None:
        ytdlp_logger.info(message)

    def warning(self, message: str) -> None:
        self.messages.append(str(message))
        ytdlp_logger.warning(message)

    def error(self, message: str) -> None:
        self.messages.append(str(message))
        ytdlp_logger.error(message)


class DownloadError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class DownloadResult:
    path: Path
    filename: str
    media_type: str
    partial: bool = False
    note: str | None = None


def download_media(
    url: str,
    dest: Path,
    max_bytes: int,
    progress: ProgressFn | None = None,
    cancel_event: threading.Event | None = None,
) -> DownloadResult:
    dest.mkdir(parents=True, exist_ok=True)
    if cancel_event and cancel_event.is_set():
        raise DownloadError("CANCELLED", "La descarga se cancelo.")
    try:
        import yt_dlp
    except ImportError as exc:
        raise DownloadError("DOWNLOAD_FAILED", "El extractor no esta disponible.") from exc

    def report(message: str, percent: int | None = None) -> None:
        if progress:
            progress(message, percent)

    def hook(status: dict) -> None:
        if cancel_event and cancel_event.is_set():
            raise DownloadError("CANCELLED", "La descarga se cancelo.")
        if status.get("status") == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            done = status.get("downloaded_bytes") or 0
            if total and done > max_bytes:
                raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")
            percent = min(int(done * 90 / total), 90) if total else None
            report("Descargando...", percent)
        elif status.get("status") == "finished":
            report("Preparando archivo...", 92)

    report("Detectando contenido...", 4)
    opts = {
        "outtmpl": str(dest / "%(id)s.%(ext)s"),
        "format": FORMAT_SELECTOR,
        "merge_output_format": "mp4",
        "noplaylist": False,
        "playlistend": 20,
        "quiet": True,
        "no_warnings": False,
        "logger": ytdlp_logger,
        "restrictfilenames": True,
        "noprogress": True,
        "socket_timeout": 20,
        "retries": 2,
        "overwrites": True,
        "max_filesize": max_bytes,
        "progress_hooks": [hook],
    }

    is_youtube = platform_name(url) == "YouTube"
    strategies = list(YOUTUBE_ATTEMPTS) if is_youtube else [("default", {})]
    info = None
    extraction_error: Exception | None = None
    rate_limited = False
    tried: set[str] = set()
    index = 0
    while index < len(strategies):
        strategy, overrides = strategies[index]
        tried.add(strategy)
        attempt_logger = _AttemptLogger()
        try:
            with yt_dlp.YoutubeDL({**opts, **overrides, "logger": attempt_logger}) as ydl:
                info = ydl.extract_info(url, download=True)
            extraction_error = None
            if strategy != "default":
                logger.info("youtube.fallback_ok strategy=%s", strategy)
            break
        except DownloadError:
            raise
        except Exception as exc:
            extraction_error = exc
            attempt_rate_limited = _is_rate_limit_text(str(exc)) or _is_rate_limit_messages(
                attempt_logger.messages
            )
            if attempt_rate_limited:
                rate_limited = True
                logger.warning("youtube.rate_limited strategy=%s", strategy)
            if not is_youtube:
                break
            if not attempt_rate_limited and not _needs_youtube_fallback(exc):
                break
            logger.warning(
                "youtube.attempt_failed strategy=%s error=%s",
                strategy,
                exc,
            )
            next_index = index + 1
            if attempt_rate_limited and "web_embedded-no-webpage" not in tried:
                next_index = _strategy_index(strategies, "web_embedded-no-webpage")
            if next_index >= len(strategies) or strategies[next_index][0] in tried:
                break
            _clear_temp_dir(dest)
            index = next_index
    if extraction_error is not None:
        if rate_limited:
            raise DownloadError("PLATFORM_BLOCKED", RATE_LIMIT_MESSAGE) from extraction_error
        from app.image_fallback import download_public_images, looks_like_image_post

        if looks_like_image_post(extraction_error):
            try:
                report("Buscando imagenes publicas...", 20)
                return download_public_images(url, dest, max_bytes, cancel_event=cancel_event)
            except DownloadError:
                raise
            except Exception as image_exc:
                raise _map_extract_error(image_exc) from image_exc
        raise _map_extract_error(extraction_error) from extraction_error

    files = _collect_media_files(dest)
    if not files:
        raise DownloadError(
            "PRIVATE_OR_UNAVAILABLE",
            "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado.",
        )

    files = [_ensure_compatible(path, dest, cancel_event, report) for path in files]
    total_size = sum(path.stat().st_size for path in files)
    if total_size > max_bytes:
        raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")

    title = ""
    duration = 0
    if isinstance(info, dict):
        title = str(info.get("title") or info.get("id") or "")
        duration = int(info.get("duration") or 0)
        entries = info.get("entries")
        if isinstance(entries, list) and entries:
            report(f"Encontramos {len(files)} archivos.", 90)
    if duration and duration > settings.max_duration_seconds:
        raise DownloadError("TOO_LARGE", "El video supera la duracion maxima permitida.")

    if len(files) == 1:
        media = files[0]
        title_stem = Path(title).stem if title else ""
        filename = safe_download_name(f"{title_stem}{media.suffix}" if title_stem else media.name)
        if Path(filename).suffix.lower() != media.suffix.lower():
            filename = f"{filename}{media.suffix}"
        report("Archivo listo.", 96)
        return DownloadResult(
            path=media,
            filename=filename,
            media_type=_media_type(media),
        )

    report("Empaquetando carrusel...", 94)
    zip_path = dest / "al-toque-carrusel.zip"
    used_names: set[str] = set()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as archive:
        for index, media in enumerate(files, start=1):
            arcname = media.name
            if arcname in used_names:
                arcname = f"{index:02d}-{media.name}"
            used_names.add(arcname)
            archive.write(media, arcname=arcname)
    for media in files:
        media.unlink(missing_ok=True)

    if zip_path.stat().st_size > max_bytes:
        raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")

    zip_name = safe_download_name(f"{title}.zip" if title else "al-toque-carrusel.zip")
    if not zip_name.endswith(".zip"):
        zip_name = f"{zip_name}.zip"
    report("Archivo listo.", 96)
    return DownloadResult(
        path=zip_path,
        filename=zip_name,
        media_type="application/zip",
    )


def _ensure_compatible(
    path: Path,
    dest: Path,
    cancel_event: threading.Event | None = None,
    progress: ProgressFn | None = None,
) -> Path:
    if cancel_event and cancel_event.is_set():
        raise DownloadError("CANCELLED", "La descarga se cancelo.")
    probe = probe_media(path)
    if not needs_transcode(path, probe):
        return path

    def on_progress(percent: int) -> None:
        if progress:
            progress("Convirtiendo video...", 92 + int(max(0, min(percent, 100)) * 3 / 100))

    converted = transcode_to_mp4(
        path,
        dest,
        probe=probe,
        timeout=settings.transcode_timeout_seconds,
        max_dimension=settings.transcode_max_dimension,
        cancel_event=cancel_event,
        on_progress=on_progress,
    )
    if cancel_event and cancel_event.is_set():
        if converted != path:
            converted.unlink(missing_ok=True)
        raise DownloadError("CANCELLED", "La descarga se cancelo.")
    if converted != path:
        path.unlink(missing_ok=True)
    return converted


def _collect_media_files(dest: Path) -> list[Path]:
    files = [
        path
        for path in dest.iterdir()
        if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS
    ]
    return sorted(files, key=lambda path: path.name)


def _media_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def _needs_youtube_fallback(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(hint in text for hint in YOUTUBE_FALLBACK_HINTS)


def _is_rate_limit_text(text: str) -> bool:
    lowered = text.lower()
    return any(hint in lowered for hint in RATE_LIMIT_HINTS)


def _is_rate_limit_messages(messages: list[str]) -> bool:
    return any(_is_rate_limit_text(message) for message in messages)


def _strategy_index(strategies: list[tuple[str, dict]], label: str) -> int:
    for position, (name, _overrides) in enumerate(strategies):
        if name == label:
            return position
    return len(strategies)


def _clear_temp_dir(dest: Path) -> None:
    try:
        children = list(dest.iterdir())
    except OSError:
        return
    for child in children:
        if child.name.startswith("."):
            continue
        try:
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
        except OSError:
            pass


def _map_extract_error(exc: Exception) -> DownloadError:
    text = str(exc).lower()
    if any(hint in text for hint in BLOCKED_HINTS):
        return DownloadError(
            "PLATFORM_BLOCKED",
            "La plataforma bloqueo la descarga desde este servidor (video restringido, eliminado o IP bloqueada). Intenta de nuevo mas tarde.",
        )
    if any(hint in text for hint in PRIVATE_HINTS):
        return DownloadError(
            "PRIVATE_OR_UNAVAILABLE",
            "Este contenido no es publico o requiere iniciar sesion.",
        )
    if "max-filesize" in text or "filesize" in text or "too large" in text:
        return DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")
    if "no downloadable video" in text or "image post" in text:
        return DownloadError(
            "DOWNLOAD_FAILED",
            "Este post no tiene un video descargable.",
        )
    return DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.")
