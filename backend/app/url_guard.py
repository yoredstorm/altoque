import ipaddress
import re
from urllib.parse import urlparse

from app.adapters import adapter_for_url
from app.normalize import normalize_url

URL_RE = re.compile(r"https://[^\s<>\"']+", re.IGNORECASE)
TRAILING_PUNCTUATION = ".,);]!?>\"'"
YOUTUBE_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")


def _host_matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == domain or host.endswith("." + domain) for domain in domains)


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

    if _host_matches(host, YOUTUBE_HOSTS):
        raise UrlGuardError("UNSUPPORTED_HOST", "YouTube no esta disponible por el momento.")

    adapter = adapter_for_url(candidate)
    if not adapter:
        raise UrlGuardError("UNSUPPORTED_HOST", "Esa red no esta soportada.")

    if not adapter.is_publication(candidate):
        raise UrlGuardError("INVALID_URL", "Pega el enlace de una publicacion concreta.")

    return normalize_url(candidate)


def _is_ip_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False
