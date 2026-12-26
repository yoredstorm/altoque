from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

ProgressFn = Callable[[str, int | None], None]


def platform_name(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    mapping = (
        ("tiktok.com", "TikTok"),
        ("instagram.com", "Instagram"),
        ("facebook.com", "Facebook"),
        ("fb.watch", "Facebook"),
        ("x.com", "X"),
        ("twitter.com", "X"),
        ("threads.net", "Threads"),
        ("threads.com", "Threads"),
        ("youtube.com", "YouTube"),
        ("youtu.be", "YouTube"),
        ("pinterest.com", "Pinterest"),
        ("pin.it", "Pinterest"),
        ("reddit.com", "Reddit"),
        ("redd.it", "Reddit"),
        ("vimeo.com", "Vimeo"),
        ("bsky.app", "Bluesky"),
    )
    for suffix, name in mapping:
        if host == suffix or host.endswith("." + suffix):
            return name
    return "Enlace"


def is_youtube_short(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()
    if host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
        return path.startswith("/shorts/")
    return False
