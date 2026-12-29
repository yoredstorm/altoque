from __future__ import annotations

import html
import json
import re
import threading
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request

from app.filenames import stamp_download_name
from app.image_fallback import (
    GOOGLEBOT_UA,
    _assert_fetch_target,
    _opener,
)
from app.media import probe_media

ALLOWED_VIDEO_HOST_SUFFIXES = ("cdninstagram.com", "fbcdn.net")
PAGE_READ_LIMIT = 2 * 1024 * 1024


def extract_instagram_progressive_video(page: str, url: str) -> dict | None:
    code_match = re.search(r"/(?:p|reel|tv)/([\w-]+)", url)
    code = code_match.group(1) if code_match else None
    if not code:
        return None
    normalized = html.unescape(page.replace("\\/", "/"))
    for block in re.findall(r"<script[^>]*>(.*?)</script>", normalized, re.DOTALL):
        if code not in block or "video_versions" not in block:
            continue
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        found = _find_progressive_video(data, code)
        if found:
            return found
    return None


def download_public_instagram_video(
    url: str,
    dest: Path,
    max_bytes: int,
    cancel_event: threading.Event | None = None,
):
    from app.downloader import DownloadError, DownloadResult, _media_type

    dest.mkdir(parents=True, exist_ok=True)
    if cancel_event and cancel_event.is_set():
        raise DownloadError("CANCELLED", "La descarga se cancelo.")

    page = _fetch_public_page(url)
    extracted = extract_instagram_progressive_video(page, url)
    if not extracted:
        raise DownloadError(
            "DOWNLOAD_FAILED",
            "No se encontro un formato descargable con audio.",
        )

    target = dest / f"{extracted['id']}.mp4"
    _download_video_to_file(extracted["url"], target, max_bytes, cancel_event)
    probe = probe_media(target)
    streams = probe.get("streams") or []
    if streams and not any(stream.get("codec_type") == "audio" for stream in streams):
        target.unlink(missing_ok=True)
        raise DownloadError(
            "DOWNLOAD_FAILED",
            "No se encontro un formato descargable con audio.",
        )

    title = extracted.get("title") or extracted["id"]
    filename = stamp_download_name(f"{Path(title).stem}.mp4")
    return DownloadResult(
        path=target,
        filename=filename,
        media_type=_media_type(target),
    )


def _find_progressive_video(obj, code: str) -> dict | None:
    if isinstance(obj, dict):
        node_code = obj.get("code") or obj.get("shortcode")
        versions = obj.get("video_versions")
        if node_code == code and isinstance(versions, list) and obj.get("has_audio") is True:
            for item in versions:
                if not isinstance(item, dict):
                    continue
                video_url = item.get("url")
                if isinstance(video_url, str) and _allowed_video_url(video_url):
                    user = obj.get("user") if isinstance(obj.get("user"), dict) else {}
                    username = user.get("username") if isinstance(user, dict) else None
                    title = f"Video by {username}" if username else code
                    return {"id": code, "url": video_url, "title": title}
        for value in obj.values():
            found = _find_progressive_video(value, code)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = _find_progressive_video(value, code)
            if found:
                return found
    return None


def _allowed_video_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host:
        return False
    return any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_VIDEO_HOST_SUFFIXES)


def _fetch_public_page(url: str) -> str:
    from app.downloader import DownloadError

    _assert_fetch_target(url, allow_page=True)
    request = Request(
        url,
        headers={
            "User-Agent": GOOGLEBOT_UA,
            "Accept": "text/html",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    try:
        with _opener().open(request, timeout=20) as response:
            data = response.read(PAGE_READ_LIMIT)
    except Exception as exc:
        raise DownloadError(
            "DOWNLOAD_FAILED",
            "No se encontro un formato descargable con audio.",
        ) from exc
    return data.decode("utf-8", "replace")


def _download_video_to_file(
    url: str,
    target: Path,
    max_bytes: int,
    cancel_event: threading.Event | None = None,
) -> int:
    from app.downloader import DownloadError

    if not _allowed_video_url(url):
        raise DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.")
    _assert_fetch_target(url, allow_page=False)
    request = Request(
        url,
        headers={"User-Agent": GOOGLEBOT_UA, "Referer": "https://www.instagram.com/"},
    )
    written = 0
    try:
        with _opener().open(request, timeout=30) as response:
            content_type = (response.headers.get("Content-Type") or "").lower()
            if content_type and not (
                content_type.startswith("video/")
                or "octet-stream" in content_type
                or content_type.startswith("binary/")
            ):
                raise ValueError("unexpected media type")
            with target.open("wb") as handle:
                while True:
                    if cancel_event and cancel_event.is_set():
                        raise DownloadError("CANCELLED", "La descarga se cancelo.")
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_bytes:
                        raise DownloadError(
                            "TOO_LARGE",
                            "El archivo supera el tamano maximo permitido.",
                        )
                    handle.write(chunk)
    except DownloadError:
        target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.") from exc
    if written <= 0:
        target.unlink(missing_ok=True)
        raise DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.")
    return written
