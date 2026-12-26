import re

from fastapi import Request

from app.config import settings

BROWSER_ID = re.compile(r"^[A-Za-z0-9_-]{8,80}$")


def client_id_from_request(request: Request) -> str:
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or "unknown"
        real_ip = request.headers.get("x-real-ip", "").strip()
        if real_ip:
            return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def browser_id_from_request(request: Request, payload_id: str | None = None) -> str | None:
    raw = (payload_id or request.headers.get("x-altoque-client") or "").strip()
    if BROWSER_ID.fullmatch(raw):
        return raw
    return None
