from __future__ import annotations

import html
import json
import logging
import re
import threading
from pathlib import Path
from urllib.parse import urlparse

from app.filenames import stamp_download_name
from app.image_fallback import GOOGLEBOT_UA, _assert_fetch_target
from app.media import probe_media

ALLOWED_VIDEO_HOST_SUFFIXES = ("cdninstagram.com", "fbcdn.net")
PAGE_READ_LIMIT = 2 * 1024 * 1024
NO_AUDIO_MESSAGE = "No se encontro un formato descargable con audio."
logger = logging.getLogger("altoque.instagram")


def extract_instagram_progressive_video(page: str, url: str) -> dict | None:
    code = _shortcode(url)
    if not code:
        return None
    for payload in _iter_json_payloads(page):
        found = _find_progressive_video(payload, code)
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

    extracted = None
    last_status = None
    saw_versions = False
    saw_audio_flag = False
    for page_url, strategy in _page_attempts(url):
        if cancel_event and cancel_event.is_set():
            raise DownloadError("CANCELLED", "La descarga se cancelo.")
        try:
            page, status = _fetch_public_page(page_url, strategy)
        except Exception as exc:
            from app.downloader import DownloadError

            if isinstance(exc, DownloadError) and exc.code in {"CANCELLED", "TOO_LARGE"}:
                raise
            logger.warning(
                "instagram.fallback.fetch_failed url=%s strategy=%s error=%s",
                page_url,
                strategy,
                exc,
            )
            continue
        last_status = status
        saw_versions = saw_versions or ("video_versions" in page)
        saw_audio_flag = saw_audio_flag or ('"has_audio":true' in page.replace(" ", "").lower())
        extracted = extract_instagram_progressive_video(page, url)
        if extracted:
            break

    if not extracted:
        logger.warning(
            "instagram.fallback.miss url=%s status=%s video_versions=%s has_audio=%s",
            url,
            last_status,
            saw_versions,
            saw_audio_flag,
        )
        raise DownloadError("NO_AUDIO_FORMAT", NO_AUDIO_MESSAGE)

    target = dest / f"{extracted['id']}.mp4"
    _download_video_to_file(extracted["url"], target, max_bytes, cancel_event)
    probe = probe_media(target)
    streams = probe.get("streams") or []
    if streams and not any(stream.get("codec_type") == "audio" for stream in streams):
        target.unlink(missing_ok=True)
        raise DownloadError("NO_AUDIO_FORMAT", NO_AUDIO_MESSAGE)

    title = extracted.get("title") or extracted["id"]
    filename = stamp_download_name(f"{Path(title).stem}.mp4")
    return DownloadResult(
        path=target,
        filename=filename,
        media_type=_media_type(target),
    )


def _shortcode(url: str) -> str | None:
    match = re.search(r"/(?:p|reel|tv)/([\w-]+)", url)
    return match.group(1) if match else None


def _page_attempts(url: str) -> list[tuple[str, str]]:
    code = _shortcode(url)
    pages = [url]
    if code:
        for candidate in (
            f"https://www.instagram.com/reel/{code}/",
            f"https://www.instagram.com/p/{code}/",
        ):
            if candidate not in pages:
                pages.append(candidate)
    attempts: list[tuple[str, str]] = []
    for page in pages:
        attempts.append((page, "chrome"))
        attempts.append((page, "googlebot"))
    return attempts


def _iter_json_payloads(page: str):
    normalized = html.unescape(page)
    sources = re.findall(r"<script[^>]*>(.*?)</script>", normalized, re.DOTALL)
    sources.append(normalized)
    decoder = json.JSONDecoder()
    seen: set[int] = set()
    for source in sources:
        text = source.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            payload = None
        if payload is not None:
            marker = id(payload)
            if marker not in seen:
                seen.add(marker)
                yield payload
            continue
        idx = 0
        while True:
            start = text.find("{", idx)
            if start < 0:
                break
            try:
                payload, end = decoder.raw_decode(text, start)
            except json.JSONDecodeError:
                idx = start + 1
                continue
            yield payload
            idx = max(end, start + 1)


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


def _curl_get(url: str, **kwargs):
    from curl_cffi import requests as curl_requests

    from app.downloader import _force_ipv4

    _force_ipv4()
    timeout = kwargs.pop("timeout", 20)
    return curl_requests.get(url, timeout=timeout, allow_redirects=True, **kwargs)


def _fetch_public_page(url: str, strategy: str) -> tuple[str, int]:
    from app.downloader import DownloadError

    _assert_fetch_target(url, allow_page=True)
    kwargs: dict = {
        "headers": {
            "Accept": "text/html",
            "Accept-Language": "en-US,en;q=0.9",
        }
    }
    if strategy == "chrome":
        kwargs["impersonate"] = "chrome"
    else:
        kwargs["headers"]["User-Agent"] = GOOGLEBOT_UA
    try:
        response = _curl_get(url, timeout=20, **kwargs)
    except Exception as exc:
        raise DownloadError("NO_AUDIO_FORMAT", NO_AUDIO_MESSAGE) from exc
    status = int(getattr(response, "status_code", 0) or 0)
    text = getattr(response, "text", "") or ""
    if not text:
        content = getattr(response, "content", b"") or b""
        text = content.decode("utf-8", "replace")
    return text[:PAGE_READ_LIMIT], status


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
    written = 0
    try:
        response = _curl_get(
            url,
            timeout=30,
            impersonate="chrome",
            stream=True,
            headers={"Referer": "https://www.instagram.com/"},
        )
        final_url = str(getattr(response, "url", url) or url)
        if not _allowed_video_url(final_url):
            raise ValueError("blocked video host")
        status = int(getattr(response, "status_code", 0) or 0)
        if status >= 400:
            raise ValueError(f"http {status}")
        headers = getattr(response, "headers", {}) or {}
        content_type = str(headers.get("Content-Type") or headers.get("content-type") or "").lower()
        if content_type and not (
            content_type.startswith("video/")
            or "octet-stream" in content_type
            or content_type.startswith("binary/")
        ):
            raise ValueError("unexpected media type")
        iterator = getattr(response, "iter_content", None)
        chunks = iterator(64 * 1024) if callable(iterator) else [getattr(response, "content", b"") or b""]
        with target.open("wb") as handle:
            for chunk in chunks:
                if cancel_event and cancel_event.is_set():
                    raise DownloadError("CANCELLED", "La descarga se cancelo.")
                if not chunk:
                    continue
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
