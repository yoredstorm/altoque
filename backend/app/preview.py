"""Optional, bounded thumbnails from local media. Never fetch a remote poster."""
from __future__ import annotations

import asyncio
import base64
from pathlib import Path

from app.downloader import DownloadArtifact

MAX_POSTER_BYTES = 48 * 1024
MAX_POSTERS = 4


async def make_poster(path: Path) -> str | None:
    """Return a small JPEG data URL, or no preview if the decoder fails."""
    try:
        process = await asyncio.create_subprocess_exec(
            "ffmpeg", "-nostdin", "-loglevel", "error",
            "-protocol_whitelist", "file,pipe",
            "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,image2,jpeg_pipe,png_pipe,webp_pipe,gif",
            "-max_alloc", "67108864", "-threads", "1", "-filter_threads", "1",
            "-i", str(path), "-map", "0:v:0", "-frames:v", "1",
            "-vf", "scale=320:320:force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-threads", "1", "-c:v", "mjpeg", "-q:v", "8",
            "-f", "image2pipe", "pipe:1",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return None
    try:
        data, _ = await asyncio.wait_for(process.communicate(), timeout=3)
        if process.returncode or not data.startswith(b"\xff\xd8") or len(data) > MAX_POSTER_BYTES:
            return None
        return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
    except TimeoutError:
        return None
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


async def build_posters(artifacts: list[DownloadArtifact], blob_limit: int) -> dict[int, str]:
    # First image for the artwork, then large media whose full bytes will not be held by the UI.
    candidates = [
        (i, item) for i, item in enumerate(artifacts, 1)
        if item.media_type.startswith(("image/", "video/"))
        and (i == 1 or item.path.stat().st_size > blob_limit)
    ]
    posters: dict[int, str] = {}
    try:
        async with asyncio.timeout(5):
            for i, item in candidates[:MAX_POSTERS]:
                poster = await make_poster(item.path)
                if poster:
                    posters[i] = poster
    except TimeoutError:
        pass
    return posters
