import re

RESERVED = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_download_name(name: str, fallback: str = "al-toque-media") -> str:
    cleaned = RESERVED.sub("_", name or "")
    cleaned = cleaned.replace("..", "_")
    cleaned = UNSAFE.sub("_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    cleaned = re.sub(r"_+\.", ".", cleaned)
    cleaned = cleaned.strip("._")
    return cleaned or fallback
