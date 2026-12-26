import ipaddress
import re
from urllib.parse import urlparse

ALLOWED_SUFFIXES = (
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "fb.watch",
    "x.com",
    "twitter.com",
    "threads.net",
    "threads.com",
    "youtube.com",
    "youtu.be",
    "pinterest.com",
    "pin.it",
    "reddit.com",
    "redd.it",
    "vimeo.com",
    "bsky.app",
)

URL_RE = re.compile(r"https://[^\s<>\"']+", re.IGNORECASE)
TRAILING_PUNCTUATION = ".,);]!?>\"'"


class UrlGuardError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def extract_and_validate_urls(raw: str) -> list[str]:
    text = (raw or "").strip()
    if not text:
        raise UrlGuardError("INVALID_URL", "Pega un enlace valido.")

    found: list[str] = []
    for match in URL_RE.finditer(text):
        candidate = extract_and_validate_url(match.group(0))
        if candidate not in found:
            found.append(candidate)
    if not found:
        raise UrlGuardError("INVALID_URL", "No encontramos un enlace https.")
    return found


def extract_and_validate_url(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise UrlGuardError("INVALID_URL", "Pega un enlace valido.")

    match = URL_RE.search(text)
    if not match:
        raise UrlGuardError("INVALID_URL", "No encontramos un enlace https.")

    candidate = match.group(0).rstrip(TRAILING_PUNCTUATION)
    parsed = urlparse(candidate)

    if parsed.scheme.lower() != "https":
        raise UrlGuardError("INVALID_URL", "Solo se aceptan enlaces https.")

    if parsed.username or parsed.password:
        raise UrlGuardError("INVALID_URL", "El enlace no es valido.")

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise UrlGuardError("INVALID_URL", "El enlace no es valido.")

    if _is_ip_host(host):
        raise UrlGuardError("UNSUPPORTED_HOST", "Esa red no esta soportada.")

    if parsed.port not in (None, 443):
        raise UrlGuardError("INVALID_URL", "El enlace no es valido.")

    if not _host_allowed(host):
        raise UrlGuardError("UNSUPPORTED_HOST", "Esa red no esta soportada.")

    if host.endswith("youtube.com") or host.endswith("youtu.be"):
        from app.adapters import is_youtube_short

        if host.endswith("youtu.be") or not is_youtube_short(candidate):
            if "/shorts/" not in parsed.path.lower():
                raise UrlGuardError("UNSUPPORTED_HOST", "Solo se aceptan YouTube Shorts.")

    return candidate


def _host_allowed(host: str) -> bool:
    return any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_SUFFIXES)


def _is_ip_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False
