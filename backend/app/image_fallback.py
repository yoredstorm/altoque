from __future__ import annotations

import html
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.filenames import safe_download_name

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


def download_public_images(url: str, dest: Path, max_bytes: int):
    from app.downloader import DownloadError, DownloadResult, _media_type

    dest.mkdir(parents=True, exist_ok=True)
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

    saved: list[Path] = []
    total = 0
    for index, image_url in enumerate(image_urls, start=1):
        suffix = Path(urlparse(image_url).path).suffix.lower() or ".jpg"
        target = dest / f"imagen-{index}{suffix}"
        data = _download_bytes(image_url)
        total += len(data)
        if total > max_bytes:
            raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")
        target.write_bytes(data)
        saved.append(target)

    if len(saved) == 1:
        media = saved[0]
        return DownloadResult(
            path=media,
            filename=safe_download_name(f"al-toque-imagen{media.suffix}"),
            media_type=_media_type(media),
        )

    import zipfile

    zip_path = dest / "al-toque-carrusel.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for media in saved:
            archive.write(media, arcname=media.name)
    return DownloadResult(
        path=zip_path,
        filename="al-toque-carrusel.zip",
        media_type="application/zip",
    )


def _fetch_page(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    ua = GOOGLEBOT_UA if "threads." in host else BROWSER_UA
    request = Request(url, headers={"User-Agent": ua, "Accept": "text/html"})
    with urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8", "replace")


def _download_bytes(url: str) -> bytes:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(
        host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_IMAGE_HOST_SUFFIXES
    ):
        raise ValueError("blocked image host")
    request = Request(url, headers={"User-Agent": BROWSER_UA, "Referer": "https://www.instagram.com/"})
    with urlopen(request, timeout=20) as response:
        return response.read()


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
