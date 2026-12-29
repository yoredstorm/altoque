from __future__ import annotations

import logging
import mimetypes
import threading
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from app.config import settings
from app.filenames import stamp_download_name
from app.media import needs_transcode, probe_media, transcode_to_mp4

ProgressFn = Callable[[str, int | None], None]
ytdlp_logger = logging.getLogger("altoque.ytdlp")

# Prefer the best H.264 video plus AAC/M4A audio so the merged MP4 needs no transcode.
# TikTok labels its codecs as h264/h265 (not avc1), so match both names.
# Instagram progressive MP4s have unknown codecs, so keep a single-file MP4 branch
# before pairing DASH streams (which may be VP9 and need a slow transcode).
# Every branch requires audio (? makes "!=none" accept unknown codecs like None)
# so an extractor with incomplete formats never silently yields a video-only file.
FORMAT_SELECTOR = (
    "bv*[vcodec~='^(avc|h264)']+ba[acodec~='^(aac|mp4a)']"
    "/b[ext=mp4][vcodec~='^(avc|h264)'][acodec~='^(aac|mp4a)']"
    "/bv*[vcodec~='^(avc|h264)']+ba[acodec!=none]"
    "/b[ext=mp4][acodec!=?none]"
    "/bv+ba[acodec~='^(aac|mp4a)']"
    "/bv+ba[acodec!=none]"
    "/b[acodec!=?none]"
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
    "rate-limited",
    "sign in to confirm",
)


class DownloadError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class DownloadArtifact:
    path: Path
    filename: str
    media_type: str


@dataclass
class DownloadResult:
    path: Path
    filename: str
    media_type: str
    partial: bool = False
    note: str | None = None
    files: list[DownloadArtifact] = field(default_factory=list)
    files_recovered: int | None = None
    files_total: int | None = None

    missing: list[int] = field(default_factory=list)

    def artifacts(self) -> list[DownloadArtifact]:
        if self.files:
            return self.files
        return [DownloadArtifact(self.path, self.filename, self.media_type)]

    def total_size(self) -> int:
        return sum(
            artifact.path.stat().st_size
            for artifact in self.artifacts()
            if artifact.path.exists()
        )


def _force_ipv4() -> None:
    """Force curl_cffi sessions to resolve IPv4 only.

    yt-dlp maps source_address="0.0.0.0" to CURLOPT_INTERFACE for curl_cffi,
    but libcurl still resolves and tries IPv6 first. Instagram answers IPv6
    clients with a degraded format list that has no audio (yt-dlp#16327).
    """
    try:
        from curl_cffi.const import CurlIpResolve, CurlOpt
        from curl_cffi.requests import Session
    except ImportError:
        return
    if getattr(Session, "_altoque_ipv4_only", False):
        return
    original_init = Session.__init__

    def init(self, *args, **kwargs):
        options = dict(kwargs.get("curl_options") or {})
        options.setdefault(CurlOpt.IPRESOLVE, CurlIpResolve.V4)
        kwargs["curl_options"] = options
        original_init(self, *args, **kwargs)

    Session.__init__ = init
    Session._altoque_ipv4_only = True


@contextmanager
def _impersonation_disabled(yt_dlp_module):
    original = yt_dlp_module.YoutubeDL._impersonate_target_available
    yt_dlp_module.YoutubeDL._impersonate_target_available = lambda _self, _target: False
    try:
        yield
    finally:
        yt_dlp_module.YoutubeDL._impersonate_target_available = original


def _is_instagram(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == "instagram.com" or host.endswith(".instagram.com")


def _should_retry_without_impersonation(url: str, exc: Exception) -> bool:
    return _is_instagram(url) and "requested format is not available" in str(exc).lower()


def download_media(
    url: str,
    dest: Path,
    max_bytes: int,
    progress: ProgressFn | None = None,
    cancel_event: threading.Event | None = None,
    mode: str = "auto",
) -> DownloadResult:
    dest.mkdir(parents=True, exist_ok=True)
    if cancel_event and cancel_event.is_set():
        raise DownloadError("CANCELLED", "La descarga se cancelo.")
    try:
        import yt_dlp
    except ImportError as exc:
        raise DownloadError("DOWNLOAD_FAILED", "El extractor no esta disponible.") from exc
    _force_ipv4()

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
    if mode != "audio" and _is_instagram(url):
        public_video = _instagram_public_video_fallback(
            url, dest, max_bytes, cancel_event, report, mode
        )
        if public_video is not None:
            return public_video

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
        # Instagram serves an audio-less format list to IPv6 clients, which makes
        # downloads slow (VP9 transcode) and silent. Bind requests to IPv4.
        "source_address": "0.0.0.0",
        "socket_timeout": 20,
        "retries": 2,
        "overwrites": True,
        "max_filesize": max_bytes,
        "progress_hooks": [hook],
    }

    if mode == "compact":
        opts["format"] = "bv[height<=720]+ba/b[height<=720]"
    elif mode == "audio":
        opts["format"] = "ba/b[acodec!=none]"
        opts.pop("merge_output_format")
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]

    def run_extract(*, disable_impersonation: bool = False):
        if disable_impersonation:
            with _impersonation_disabled(yt_dlp):
                with yt_dlp.YoutubeDL(opts) as ydl:
                    return ydl.extract_info(url, download=True)
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=True)

    try:
        info = run_extract()
    except DownloadError:
        raise
    except Exception as exc:
        from app.image_fallback import download_public_images, looks_like_image_post

        if mode == "auto" and looks_like_image_post(exc):
            try:
                report("Buscando imagenes publicas...", 20)
                return download_public_images(url, dest, max_bytes, cancel_event=cancel_event)
            except DownloadError:
                raise
            except Exception as image_exc:
                raise _map_extract_error(image_exc) from image_exc
        if _should_retry_without_impersonation(url, exc):
            # Instagram can return a format list without audio to impersonated
            # requests from servers. The public webpage still carries the full
            # media JSON, so retry once without impersonation (webpage fallback).
            report("Buscando otro formato...", 6)
            try:
                info = run_extract(disable_impersonation=True)
            except DownloadError:
                raise
            except Exception as retry_exc:
                if mode == "auto" and looks_like_image_post(retry_exc):
                    try:
                        report("Buscando imagenes publicas...", 20)
                        return download_public_images(url, dest, max_bytes, cancel_event=cancel_event)
                    except DownloadError:
                        raise
                    except Exception as image_exc:
                        raise _map_extract_error(image_exc) from image_exc
                raise _map_extract_error(retry_exc) from retry_exc
        else:
            raise _map_extract_error(exc) from exc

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
        filename = stamp_download_name(f"{title_stem}{media.suffix}" if title_stem else media.name)
        if Path(filename).suffix.lower() != media.suffix.lower():
            filename = stamp_download_name(f"{filename}{media.suffix}")
        report("Archivo listo.", 96)
        return DownloadResult(
            path=media,
            filename=filename,
            media_type=_media_type(media),
        )

    artifacts = _build_multi_artifacts(files, title)
    report("Archivos listos.", 96)
    first = artifacts[0]
    return DownloadResult(
        path=first.path,
        filename=first.filename,
        media_type=first.media_type,
        files=artifacts,
    )


def _build_multi_artifacts(files: list[Path], title: str) -> list[DownloadArtifact]:
    title_stem = Path(title).stem if title else ""
    artifacts: list[DownloadArtifact] = []
    used_names: set[str] = set()
    for index, media in enumerate(files, start=1):
        stem = f"{title_stem}-{index:02d}" if title_stem else media.stem
        candidate = stamp_download_name(f"{stem}{media.suffix}")
        if Path(candidate).suffix.lower() != media.suffix.lower():
            candidate = stamp_download_name(f"{candidate}{media.suffix}")
        if candidate.lower() in used_names:
            candidate = stamp_download_name(
                f"{Path(candidate).stem}-{index:02d}{media.suffix}"
            )
        used_names.add(candidate.lower())
        artifacts.append(
            DownloadArtifact(
                path=media,
                filename=candidate,
                media_type=_media_type(media),
            )
        )
    return artifacts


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


def _instagram_public_video_fallback(
    url: str,
    dest: Path,
    max_bytes: int,
    cancel_event: threading.Event | None,
    report: ProgressFn,
    mode: str,
) -> DownloadResult | None:
    if mode == "audio" or not _is_instagram(url):
        return None
    from app.instagram_fallback import download_public_instagram_video

    report("Buscando el video publico...", 20)
    try:
        return download_public_instagram_video(
            url, dest, max_bytes, cancel_event=cancel_event
        )
    except DownloadError as exc:
        if exc.code in {"CANCELLED", "TOO_LARGE"}:
            raise
        return None
    except Exception:
        return None


def _map_extract_error(exc: Exception) -> DownloadError:
    text = str(exc).lower()
    if "requested format is not available" in text:
        return DownloadError(
            "NO_AUDIO_FORMAT",
            "No se encontro un formato descargable con audio.",
        )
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
