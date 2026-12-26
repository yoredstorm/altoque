import re
from datetime import datetime
from pathlib import Path

RESERVED = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
NUMBERED_STEM = re.compile(r"^(.*)-(\d{2})$")


def safe_download_name(name: str, fallback: str = "al-toque-media") -> str:
    cleaned = RESERVED.sub("_", name or "")
    cleaned = cleaned.replace("..", "_")
    cleaned = UNSAFE.sub("_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    cleaned = re.sub(r"_+\.", ".", cleaned)
    cleaned = cleaned.strip("._")
    return cleaned or fallback


def download_stamp(now: datetime | None = None) -> str:
    current = now or datetime.now()
    return current.strftime("%Y%m%d-%H%M%S")


def stamp_download_name(name: str, fallback: str = "al-toque-media", now: datetime | None = None) -> str:
    safe = safe_download_name(name, fallback)
    stamp = download_stamp(now)
    suffix = Path(safe).suffix
    stem = Path(safe).stem
    numbered = NUMBERED_STEM.match(stem)
    if numbered:
        stamped = f"{numbered.group(1)}-{stamp}-{numbered.group(2)}{suffix}"
    else:
        stamped = f"{stem}-{stamp}{suffix}"
    return safe_download_name(stamped, fallback)
