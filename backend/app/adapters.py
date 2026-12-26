from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from app.normalize import normalize_url


@dataclass(frozen=True)
class PlatformAdapter:
    name: str
    suffixes: tuple[str, ...]
    publication_patterns: tuple[re.Pattern[str], ...]
    capabilities: dict[str, str]
    availability: str = "supported"

    def matches(self, host: str) -> bool:
        return any(host == suffix or host.endswith("." + suffix) for suffix in self.suffixes)

    def is_publication(self, url: str) -> bool:
        path = urlparse(url).path
        return any(pattern.search(path) for pattern in self.publication_patterns)

    def canonical_key(self, url: str) -> str:
        parsed = urlparse(normalize_url(url))
        return f"{self.name}:{parsed.path.lower()}"


ADAPTERS: tuple[PlatformAdapter, ...] = (
    PlatformAdapter(
        name="TikTok",
        suffixes=("tiktok.com",),
        publication_patterns=(
            re.compile(r"/video/\d+", re.I),
            re.compile(r"/photo/\d+", re.I),
            re.compile(r"^/t/[\w-]+", re.I),
            re.compile(r"^/[\w-]+/?$", re.I),
        ),
        capabilities={
            "video": "yt-dlp",
            "reel": "yt-dlp",
            "image": "yt-dlp-or-public-page",
            "carousel": "partial-public",
        },
    ),
    PlatformAdapter(
        name="Instagram",
        suffixes=("instagram.com",),
        publication_patterns=(
            re.compile(r"/(p|reel|tv)/[\w-]+", re.I),
        ),
        capabilities={
            "video": "yt-dlp",
            "reel": "yt-dlp",
            "image": "public-page",
            "carousel": "public-page",
        },
    ),
    PlatformAdapter(
        name="Facebook",
        suffixes=("facebook.com", "fb.watch"),
        publication_patterns=(
            re.compile(r"/reel/\d+", re.I),
            re.compile(r"/videos/\d+", re.I),
            re.compile(r"/watch", re.I),
            re.compile(r"/share/", re.I),
            re.compile(r"^/[\w.-]+/?$", re.I),
        ),
        capabilities={"video": "yt-dlp", "reel": "yt-dlp", "image": "limited"},
    ),
    PlatformAdapter(
        name="X",
        suffixes=("x.com", "twitter.com"),
        publication_patterns=(re.compile(r"/status/\d+", re.I),),
        capabilities={"video": "yt-dlp", "image": "yt-dlp", "gif": "yt-dlp"},
    ),
    PlatformAdapter(
        name="Threads",
        suffixes=("threads.net", "threads.com"),
        publication_patterns=(re.compile(r"/post/[\w-]+", re.I), re.compile(r"/t/[\w-]+", re.I)),
        capabilities={"video": "yt-dlp", "image": "public-page", "carousel": "public-page"},
    ),
    PlatformAdapter(
        name="YouTube",
        suffixes=("youtube.com", "youtu.be", "youtube-nocookie.com"),
        publication_patterns=(re.compile(r"/shorts/[\w-]+", re.I),),
        capabilities={"short": "yt-dlp"},
    ),
    PlatformAdapter(
        name="Pinterest",
        suffixes=("pinterest.com", "pin.it"),
        publication_patterns=(
            re.compile(r"/pin/[\w-]+", re.I),
            re.compile(r"^/[\w-]+/?$", re.I),
        ),
        capabilities={"image": "yt-dlp", "video": "yt-dlp"},
    ),
    PlatformAdapter(
        name="Reddit",
        suffixes=("reddit.com", "redd.it"),
        publication_patterns=(
            re.compile(r"/comments/[\w]+", re.I),
            re.compile(r"^/[\w]+/?$", re.I),
        ),
        capabilities={"video": "yt-dlp", "image": "yt-dlp", "gif": "yt-dlp"},
    ),
    PlatformAdapter(
        name="Vimeo",
        suffixes=("vimeo.com",),
        publication_patterns=(re.compile(r"/\d+", re.I),),
        capabilities={"video": "yt-dlp", "clip": "yt-dlp"},
    ),
    PlatformAdapter(
        name="Bluesky",
        suffixes=("bsky.app",),
        publication_patterns=(re.compile(r"/profile/[^/]+/post/[\w]+", re.I),),
        capabilities={"video": "yt-dlp", "image": "yt-dlp"},
    ),
)


def adapter_for_url(url: str) -> PlatformAdapter | None:
    host = (urlparse(url).hostname or "").lower()
    for adapter in ADAPTERS:
        if adapter.matches(host):
            return adapter
    return None


def platform_name(url: str) -> str:
    adapter = adapter_for_url(url)
    return adapter.name if adapter else "Enlace"


def is_youtube_short(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()
    if host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
        return path.startswith("/shorts/")
    return False


def canonical_key(url: str) -> str:
    adapter = adapter_for_url(url)
    if not adapter:
        return normalize_url(url)
    return adapter.canonical_key(url)


def capability_matrix() -> list[dict]:
    return [
        {
            "platform": adapter.name,
            "availability": adapter.availability,
            "capabilities": adapter.capabilities,
        }
        for adapter in ADAPTERS
    ]
