from __future__ import annotations

import json
import subprocess
from pathlib import Path

COMPATIBLE_IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def probe_media(path: Path) -> dict:
    try:
        completed = subprocess.run(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            check=True,
            capture_output=True,
            timeout=20,
            text=True,
        )
    except (subprocess.SubprocessError, OSError, FileNotFoundError):
        return {}
    try:
        return json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def needs_transcode(path: Path, probe: dict) -> bool:
    suffix = path.suffix.lower()
    if suffix in COMPATIBLE_IMAGE or suffix == ".zip":
        return False
    if suffix in {".mp4", ".webm", ".m4a", ".mp3"} and not probe:
        return False
    streams = probe.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    if not video:
        return suffix not in {".mp4", ".webm", ".m4a", ".mp3"}
    container = str((probe.get("format") or {}).get("format_name") or "")
    video_ok = str(video.get("codec_name") or "").lower() in {"h264", "avc1"}
    audio_ok = audio is None or str(audio.get("codec_name") or "").lower() in {"aac", "mp3"}
    container_ok = "mp4" in container or suffix == ".mp4"
    if suffix in {".mp4", ".webm"} and video_ok and audio_ok:
        return False
    return not (video_ok and audio_ok and container_ok)


def transcode_to_mp4(path: Path, dest: Path, timeout: int = 60) -> Path:
    target = dest / f"{path.stem}-compat.mp4"
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(path),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(target),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
        return path
    if code != 0 or not target.exists():
        return path
    return target
