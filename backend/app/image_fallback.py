from __future__ import annotations

import html
import json
import re
import threading
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.filenames import stamp_download_name
from app.netguard import assert_public_destination

GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
BROWSER_UA = "Mozilla/5.0"
IMAGE_URL_RE = re.compile(
    r"https://[^\"'\s<>]+(?:cdninstagram\.com|fbcdn\.net)/[^\"'\s<>]+",
    re.IGNORECASE,
)
ALLOWED_IMAGE_HOST_SUFFIXES = ("cdninstagram.com", "fbcdn.net")
PROFILE_MARKERS = ("-19/",)


def looks_like_image_post(error: Exception) -> bool:
    text = str(error).lower()
    return any(
        hint in text
        for hint in (
            "no video",
            "no downloadable video",
            "image post",
            "no video formats",
            "images are not supported",
            "there is no video",
        )
    )


def extract_instagram_images(page: str, url: str) -> list[str]:
    code_match = re.search(r"/(?:p|reel|tv)/([\w-]+)", url)
    code = code_match.group(1) if code_match else None
    images: list[str] = []
    normalized = html.unescape(page.replace("\\/", "/"))
    for block in re.findall(r"<script[^>]*>(.*?)</script>", normalized, re.DOTALL):
        if code and code not in block:
            continue
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        _collect_instagram_images(data, code, images)
    unique: list[str] = []
    seen: set[str] = set()
    for image in images:
        path = urlparse(image).path
        if path in seen:
            continue
        seen.add(path)
        unique.append(image)
    return unique


def _collect_instagram_images(obj, code: str | None, out: list[str]) -> None:
    if isinstance(obj, dict):
        node_code = obj.get("code") or obj.get("shortcode")
        if not code or node_code == code or "carousel_media" in obj or "edge_sidecar_to_children" in obj:
            if node_code in (None, code) or "carousel_media" in obj:
                _images_from_media(obj, out)
                carousel = obj.get("carousel_media")
                if isinstance(carousel, list):
                    for item in carousel:
                        if isinstance(item, dict):
                            _images_from_media(item, out)
                sidecar = ((obj.get("edge_sidecar_to_children") or {}).get("edges")) or []
                for edge in sidecar:
                    node = edge.get("node") if isinstance(edge, dict) else None
                    if isinstance(node, dict):
                        display = node.get("display_url")
                        if display:
                            out.append(display)
                display = obj.get("display_url")
                if display and (not code or node_code == code):
                    out.append(display)
        for value in obj.values():
            _collect_instagram_images(value, code, out)
    elif isinstance(obj, list):
        for value in obj:
            _collect_instagram_images(value, code, out)


def extract_og_image(page: str) -> list[str]:
    normalized = html.unescape(page.replace("\\/", "/"))
    match = re.search(
        r'property=["\']og:image["\']\s+content=["\']([^"\']+)["\']',
        normalized,
        re.IGNORECASE,
    )
    if not match:
        match = re.search(
            r'content=["\']([^"\']+)["\']\s+property=["\']og:image["\']',
            normalized,
            re.IGNORECASE,
        )
    if not match:
        return []
    urls = extract_image_urls(f'<meta property="og:image" content="{match.group(1)}" />')
    return urls[:1]


def extract_image_urls(page: str) -> list[str]:
    normalized = html.unescape(page.replace("\\/", "/"))
    found: list[str] = []
    seen_paths: set[str] = set()

    og_match = re.search(
        r'property=["\']og:image["\']\s+content=["\']([^"\']+)["\']',
        normalized,
        re.IGNORECASE,
    )
    candidates = []
    if og_match:
        candidates.append(og_match.group(1))
    candidates.extend(IMAGE_URL_RE.findall(normalized))

    for raw in candidates:
        candidate = raw.rstrip("\\).,;]")
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
        if not any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_IMAGE_HOST_SUFFIXES):
            continue
        if host.startswith("static."):
            continue
        path = parsed.path.lower()
        if any(marker in path for marker in PROFILE_MARKERS):
            continue
        if not any(path.endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp")):
            continue
        if path in seen_paths:
            continue
        seen_paths.add(path)
        found.append(candidate)

    return found


def download_public_images(
    url: str,
    dest: Path,
    max_bytes: int,
    cancel_event: threading.Event | None = None,
    max_items: int = 20,
    retry_indices: list[int] | None = None,
):
    from app.downloader import DownloadArtifact, DownloadError, DownloadResult, _media_type

    dest.mkdir(parents=True, exist_ok=True)
    if cancel_event and cancel_event.is_set():
        raise DownloadError("CANCELLED", "La descarga se cancelo.")
    page = _fetch_page(url)
    host = (urlparse(url).hostname or "").lower()
    if "threads." in host:
        image_urls = _threads_json_images(page, url) or extract_og_image(page)
    elif "instagram." in host:
        image_urls = extract_instagram_images(page, url) or extract_og_image(page)
    else:
        image_urls = extract_image_urls(page)

    if not image_urls:
        raise DownloadError(
            "PRIVATE_OR_UNAVAILABLE",
            "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado.",
        )

    selected = set(retry_indices or [])
    discovered = len(selected) if selected else len(image_urls)
    truncated = discovered > max_items
    image_urls = image_urls[:max_items]
    saved: list[Path] = []
    missing = selected.copy()
    total = 0
    for index, image_url in enumerate(image_urls, start=1):
        if cancel_event and cancel_event.is_set():
            raise DownloadError("CANCELLED", "La descarga se cancelo.")
        if selected and index not in selected:
            continue
        suffix = Path(urlparse(image_url).path).suffix.lower() or ".jpg"
        target = dest / f"imagen-{index:02d}{suffix}"
        try:
            written = _download_to_file(image_url, target, max_bytes - total, cancel_event)
        except Exception:
            missing.add(index)
            continue
        total += written
        if total > max_bytes:
            raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")
        missing.discard(index)
        saved.append(target)

    if not saved:
        raise DownloadError(
            "PRIVATE_OR_UNAVAILABLE",
            "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado.",
        )
    partial = truncated or bool(missing)

    if len(saved) == 1:
        media = saved[0]
        return DownloadResult(
            path=media,
            filename=stamp_download_name(f"al-toque-imagen{media.suffix}"),
            media_type=_media_type(media),
            partial=partial,
            note="Recuperacion parcial del carrusel." if partial else None,
            files_recovered=len(saved),
            files_total=discovered,
            missing=sorted(missing),
        )

    artifacts = [
        DownloadArtifact(
            path=media,
            filename=stamp_download_name(f"al-toque-{media.stem.split('-')[-1]}{media.suffix}"),
            media_type=_media_type(media),
        )
        for media in saved
    ]
    first = artifacts[0]
    return DownloadResult(
        path=first.path,
        filename=first.filename,
        media_type=first.media_type,
        partial=partial,
        note="Recuperacion parcial del carrusel." if partial else None,
        files=artifacts,
        files_recovered=len(saved),
        files_total=discovered,
        missing=sorted(missing),
    )


class _SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _assert_fetch_target(newurl, allow_page=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener():
    return build_opener(_SafeRedirect)


def _assert_fetch_target(url: str, allow_page: bool = False) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        raise ValueError("blocked image host")
    allowed_page = allow_page and any(
        host == suffix or host.endswith("." + suffix)
        for suffix in ("instagram.com", "threads.net", "threads.com", "cdninstagram.com", "fbcdn.net")
    )
    allowed_image = any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_IMAGE_HOST_SUFFIXES)
    if not (allowed_page or allowed_image):
        raise ValueError("blocked image host")
    assert_public_destination(url)


def _fetch_page(url: str) -> str:
    _assert_fetch_target(url, allow_page=True)
    host = (urlparse(url).hostname or "").lower()
    ua = GOOGLEBOT_UA if "threads." in host else BROWSER_UA
    request = Request(url, headers={"User-Agent": ua, "Accept": "text/html"})
    with _opener().open(request, timeout=20) as response:
        data = response.read(2 * 1024 * 1024)
        return data.decode("utf-8", "replace")


def _download_to_file(
    url: str,
    target: Path,
    max_bytes: int,
    cancel_event: threading.Event | None = None,
) -> int:
    _assert_fetch_target(url, allow_page=False)
    request = Request(url, headers={"User-Agent": BROWSER_UA, "Referer": "https://www.instagram.com/"})
    written = 0
    with _opener().open(request, timeout=20) as response:
        content_type = (response.headers.get("Content-Type") or "").lower()
        if content_type and not content_type.startswith("image/") and "octet-stream" not in content_type:
            raise ValueError("unexpected media type")
        with target.open("wb") as handle:
            while True:
                if cancel_event and cancel_event.is_set():
                    raise ValueError("cancelled")
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise ValueError("too large")
                handle.write(chunk)
    return written


def _threads_json_images(page: str, url: str) -> list[str]:
    code_match = re.search(r"/post/([\w-]+)|/t/([\w-]+)", url)
    code = next((group for group in (code_match.groups() if code_match else ()) if group), None)
    images: list[str] = []
    for block in re.findall(r'<script type="application/json"[^>]*>(.*?)</script>', page, re.DOTALL):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        _collect_thread_images(data, code, images)
    # Keep order, drop duplicates by path
    unique: list[str] = []
    seen: set[str] = set()
    for image in images:
        path = urlparse(image).path
        if path in seen:
            continue
        seen.add(path)
        unique.append(image)
    return unique


def _collect_thread_images(obj, code: str | None, out: list[str]) -> None:
    if isinstance(obj, dict):
        if code and obj.get("code") == code:
            _images_from_media(obj, out)
            carousel = obj.get("carousel_media")
            if isinstance(carousel, list):
                for item in carousel:
                    if isinstance(item, dict):
                        _images_from_media(item, out)
        for value in obj.values():
            _collect_thread_images(value, code, out)
    elif isinstance(obj, list):
        for value in obj:
            _collect_thread_images(value, code, out)


def _images_from_media(media: dict, out: list[str]) -> None:
    candidates = ((media.get("image_versions2") or {}).get("candidates")) or []
    best = None
    best_area = -1
    for candidate in candidates:
        image_url = candidate.get("url")
        if not image_url:
            continue
        area = int(candidate.get("width") or 0) * int(candidate.get("height") or 0)
        if area >= best_area:
            best = image_url
            best_area = area
    if best:
        out.append(best)
