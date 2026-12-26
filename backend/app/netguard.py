import ipaddress
import socket
from urllib.parse import urlparse

from app.url_guard import UrlGuardError

BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def assert_public_destination(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        raise UrlGuardError("INVALID_URL", "Solo se aceptan enlaces https.")

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise UrlGuardError("INVALID_URL", "El enlace no es valido.")

    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UrlGuardError("INVALID_URL", "No se pudo resolver el enlace.") from exc

    if not infos:
        raise UrlGuardError("INVALID_URL", "No se pudo resolver el enlace.")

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
            or any(ip in network for network in BLOCKED_NETWORKS)
        ):
            raise UrlGuardError("UNSUPPORTED_HOST", "Esa red no esta soportada.")


def assert_public_https_url(url: str) -> None:
    assert_public_destination(url)
