from __future__ import annotations

import mimetypes
import subprocess
import threading
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.filenames import safe_download_name

ProgressFn = Callable[[str, int | None], None]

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


def download_media(
    url: str,
    dest: Path,
    max_bytes: int,
    progress: ProgressFn | None = None,
    cancel_event: threading.Event | None = None,
) -> DownloadResult:
    dest.mkdir(parents=True, exist_ok=True)
    try:
        import yt_dlp
    except ImportError as exc:
        raise DownloadError("DOWNLOAD_FAILED", "El extractor no esta disponible.") from exc

    def report(message: str, percent: int | None = None) -> None:
        if progress:
            progress(message, percent)

    def hook(status: dict) -> None:
        if cancel_event and cancel_event.is_set():
            raise DownloadError("TIMEOUT", "La descarga tardo demasiado.")
        if status.get("status") == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            done = status.get("downloaded_bytes") or 0
            percent = int(done * 100 / total) if total else None
            report("Descargando...", percent)
        elif status.get("status") == "finished":
            report("Preparando archivo...", 96)

    report("Detectando contenido...", 4)
    opts = {
        "outtmpl": str(dest / "%(id)s.%(ext)s"),
        "format": "bv*[vcodec^=avc1]+ba/b[vcodec^=avc1]/bv*+ba/b",
        "merge_output_format": "mp4",
        "noplaylist": False,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": True,
        "noprogress": True,
        "socket_timeout": 20,
        "retries": 2,
        "overwrites": True,
        "max_filesize": max_bytes,
        "progress_hooks": [hook],
    }

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except DownloadError:
        raise
    except Exception as exc:
        from app.image_fallback import download_public_images, looks_like_image_post

        if looks_like_image_post(exc):
            try:
                report("Buscando imagenes publicas...", 20)
                return download_public_images(url, dest, max_bytes)
            except DownloadError:
                raise
            except Exception as image_exc:
                raise _map_extract_error(image_exc) from image_exc
        raise _map_extract_error(exc) from exc

    files = _collect_media_files(dest)
    if not files:
        raise DownloadError(
            "PRIVATE_OR_UNAVAILABLE",
            "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado.",
        )

    files = [_ensure_compatible(path, dest) for path in files]
    total_size = sum(path.stat().st_size for path in files)
    if total_size > max_bytes:
        raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")

    title = ""
    if isinstance(info, dict):
        title = str(info.get("title") or info.get("id") or "")
        entries = info.get("entries")
        if isinstance(entries, list) and entries:
            report(f"Encontramos {len(files)} archivos.", 90)

    if len(files) == 1:
        media = files[0]
        title_stem = Path(title).stem if title else ""
        filename = safe_download_name(f"{title_stem}{media.suffix}" if title_stem else media.name)
        if Path(filename).suffix.lower() != media.suffix.lower():
            filename = f"{filename}{media.suffix}"
        report("Descarga iniciada.", 100)
        return DownloadResult(
            path=media,
            filename=filename,
            media_type=_media_type(media),
        )

    report("Empaquetando carrusel...", 97)
    zip_path = dest / "al-toque-carrusel.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for media in files:
            archive.write(media, arcname=media.name)

    if zip_path.stat().st_size > max_bytes:
        raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")

    zip_name = safe_download_name(f"{title}.zip" if title else "al-toque-carrusel.zip")
    if not zip_name.endswith(".zip"):
        zip_name = f"{zip_name}.zip"
    report("Descarga iniciada.", 100)
    return DownloadResult(
        path=zip_path,
        filename=zip_name,
        media_type="application/zip",
    )


COMPATIBLE_VIDEO = {".mp4", ".webm"}
COMPATIBLE_IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _ensure_compatible(path: Path, dest: Path) -> Path:
    suffix = path.suffix.lower()
    if suffix in COMPATIBLE_VIDEO or suffix in COMPATIBLE_IMAGE or suffix == ".zip":
        return path
    target = dest / f"{path.stem}-compat.mp4"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(path), "-c:v", "libx264", "-c:a", "aac", str(target)],
            check=True,
            capture_output=True,
            timeout=60,
        )
    except (subprocess.SubprocessError, OSError):
        return path
    return target if target.exists() else path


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


def _map_extract_error(exc: Exception) -> DownloadError:
    text = str(exc).lower()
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
