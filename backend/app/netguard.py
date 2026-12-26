import ipaddress
import socket
from urllib.parse import urlparse

from app.url_guard import UrlGuardError


def assert_public_destination(url: str) -> None:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    if not host:
        raise UrlGuardError("INVALID_URL", "El enlace no es valido.")

    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UrlGuardError("INVALID_URL", "No se pudo resolver el enlace.") from exc

    for info in infos:
        address = info[4][0]
        ip = ipaddress.ip_address(address)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise UrlGuardError("UNSUPPORTED_HOST", "Esa red no esta soportada.")
