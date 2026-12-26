from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

COMPATIBLE_IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
LOW_MEMORY_X264 = "ref=1:bframes=0:rc-lookahead=0:sync-lookahead=0"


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


def build_transcode_command(
    source: Path,
    target: Path,
    probe: dict | None = None,
    max_dimension: int = 1920,
) -> list[str]:
    probe = probe or {}
    streams = probe.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), {})
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)

    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-progress",
        "pipe:1",
        "-nostats",
        "-threads",
        "1",
        "-i",
        str(source),
    ]
    scale_filter = _scale_filter(video, max_dimension)
    if scale_filter:
        cmd.extend(["-vf", scale_filter])
    cmd.extend(
        [
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "26",
            "-pix_fmt",
            "yuv420p",
            "-threads:v",
            "1",
            "-filter_threads",
            "1",
            "-tune",
            "zerolatency",
            "-x264-params",
            LOW_MEMORY_X264,
        ]
    )
    audio_codec = str((audio or {}).get("codec_name") or "").lower()
    if audio is None:
        cmd.append("-an")
    elif audio_codec == "aac":
        cmd.extend(["-c:a", "copy"])
    else:
        cmd.extend(["-c:a", "aac", "-b:a", "128k"])
    cmd.extend(["-movflags", "+faststart", str(target)])
    return cmd


def transcode_to_mp4(
    path: Path,
    dest: Path,
    *,
    probe: dict | None = None,
    timeout: int = 120,
    max_dimension: int = 1920,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int], None] | None = None,
) -> Path:
    target = dest / f"{path.stem}-compat.mp4"
    probe = probe if probe is not None else probe_media(path)
    duration = _probe_duration(probe)
    cmd = build_transcode_command(path, target, probe, max_dimension=max_dimension)
    popen_kwargs: dict = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.DEVNULL,
        "stdin": subprocess.DEVNULL,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        popen_kwargs["start_new_session"] = True
    try:
        process = subprocess.Popen(cmd, **popen_kwargs)
    except (OSError, ValueError):
        return path

    lines: queue.Queue[str | None] = queue.Queue()

    def pump() -> None:
        try:
            assert process.stdout is not None
            for line in process.stdout:
                lines.put(line)
        except (OSError, ValueError):
            pass
        finally:
            lines.put(None)

    reader = threading.Thread(target=pump, name="ffmpeg-progress", daemon=True)
    reader.start()

    deadline = time.monotonic() + max(timeout, 0.1)
    last_percent = -1
    cancelled = False
    timed_out = False
    while True:
        if cancel_event and cancel_event.is_set():
            cancelled = True
            _stop_process(process)
            break
        while True:
            try:
                line = lines.get_nowait()
            except queue.Empty:
                break
            if line is None:
                continue
            percent = _parse_progress_percent(line, duration)
            if percent is not None and percent != last_percent and on_progress:
                last_percent = percent
                on_progress(percent)
        returncode = process.poll()
        if returncode is not None:
            _drain_progress(lines, duration, on_progress, last_percent)
            break
        if time.monotonic() >= deadline:
            timed_out = True
            _stop_process(process)
            break
        time.sleep(0.08)

    if cancelled or timed_out or process.returncode != 0 or not target.exists():
        target.unlink(missing_ok=True)
        return path
    return target


def _scale_filter(video: dict, max_dimension: int) -> str | None:
    if max_dimension <= 0:
        return None
    try:
        width = int(video.get("width") or 0)
        height = int(video.get("height") or 0)
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0 or max(width, height) <= max_dimension:
        return None
    if width >= height:
        return f"scale={max_dimension}:-2"
    return f"scale=-2:{max_dimension}"


def _probe_duration(probe: dict) -> float:
    values: list[float] = []
    try:
        format_duration = float((probe.get("format") or {}).get("duration") or 0)
        if format_duration > 0:
            values.append(format_duration)
    except (TypeError, ValueError):
        pass
    for stream in probe.get("streams") or []:
        try:
            duration = float(stream.get("duration") or 0)
        except (TypeError, ValueError):
            continue
        if duration > 0:
            values.append(duration)
    return max(values) if values else 0.0


def _parse_progress_percent(line: str, duration: float) -> int | None:
    if not duration:
        return None
    key, sep, raw = line.partition("=")
    if not sep or key.strip() not in {"out_time_us", "out_time_ms"}:
        return None
    try:
        seconds = int(raw.strip()) / 1_000_000
    except ValueError:
        return None
    return max(0, min(100, int(seconds * 100 / duration)))


def _drain_progress(
    lines: queue.Queue[str | None],
    duration: float,
    on_progress: Callable[[int], None] | None,
    last_percent: int,
) -> None:
    if not on_progress:
        return
    while True:
        try:
            line = lines.get_nowait()
        except queue.Empty:
            return
        if line is None:
            continue
        percent = _parse_progress_percent(line, duration)
        if percent is not None and percent != last_percent:
            last_percent = percent
            on_progress(percent)


def _stop_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        if process.poll() is None:
            process.kill()
    except OSError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
            process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            pass
