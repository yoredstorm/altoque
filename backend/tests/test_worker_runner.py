from __future__ import annotations

import asyncio
import os
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from app.downloader import DownloadError


def _runner():
    from app import runner

    return runner


def _script(tmp_path: Path, body: str) -> list[str]:
    path = tmp_path / "fake_worker.py"
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return [sys.executable, "-u", str(path)]


def _pid_alive(pid: int) -> bool:
    if os.name == "posix":
        stat_path = Path(f"/proc/{pid}/stat")
        if stat_path.exists():
            try:
                state = stat_path.read_text().rsplit(") ", 1)[1].split()[0]
            except (OSError, IndexError):
                return False
            return state != "Z"
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes

    process_query_limited_information = 0x1000
    handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        return False
    try:
        exit_code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
        return exit_code.value == 259
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


async def _wait_pids_dead(pids: list[int], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(_pid_alive(pid) for pid in pids):
            return True
        await asyncio.sleep(0.05)
    return False


OK_SCRIPT = """
import json, sys
from pathlib import Path
url, dest, max_bytes = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
(dest / "args.txt").write_text(f"{url}|{max_bytes}")
print(json.dumps({"type": "progress", "message": "Descargando...", "percent": 40}), flush=True)
print(json.dumps({"type": "progress", "message": "Descargando...", "percent": 80}), flush=True)
target = dest / "clip.mp4"
target.write_bytes(b"from-worker")
print(json.dumps({
    "type": "result", "path": str(target), "filename": "clip.mp4",
    "media_type": "video/mp4", "partial": False, "note": None,
}), flush=True)
"""

ERROR_SCRIPT = """
import json, sys
print(json.dumps({"type": "error", "code": "PRIVATE_OR_UNAVAILABLE", "message": "privado"}), flush=True)
sys.exit(1)
"""

OUTSIDE_SCRIPT = """
import json, sys
from pathlib import Path
dest = Path(sys.argv[2])
outside = dest.parent / "outside.mp4"
outside.write_bytes(b"outside")
print(json.dumps({
    "type": "result", "path": str(outside), "filename": "outside.mp4",
    "media_type": "video/mp4", "partial": False, "note": None,
}), flush=True)
"""

CRASH_SCRIPT = """
import sys
print("not json", flush=True)
sys.exit(3)
"""

SLEEP_SCRIPT = """
import json, os, subprocess, sys, time
from pathlib import Path
dest = Path(sys.argv[2])
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
(dest / "pids.txt").write_text(f"{os.getpid()}\\n{child.pid}")
print(json.dumps({"type": "progress", "message": "Descargando...", "percent": 10}), flush=True)
time.sleep(60)
"""

MEMORY_SCRIPT = """
import json, sys, time
blob = b"x" * (80 * 1024 * 1024)
print(json.dumps({"type": "progress", "message": "Descargando...", "percent": 10}), flush=True)
time.sleep(30)
"""


async def test_runner_collects_progress_and_result(tmp_path: Path):
    dest = tmp_path / "work"
    progress: list[tuple[str, int | None]] = []
    result = await _runner().run_worker_download(
        "https://www.tiktok.com/@a/video/123",
        dest,
        4321,
        timeout_seconds=10,
        progress=lambda message, percent: progress.append((message, percent)),
        command=_script(tmp_path, OK_SCRIPT),
        memory_limit_mb=0,
    )
    assert result.filename == "clip.mp4"
    assert result.media_type == "video/mp4"
    assert result.path == dest / "clip.mp4"
    assert result.path.read_bytes() == b"from-worker"
    assert ("Descargando...", 40) in progress
    assert ("Descargando...", 80) in progress
    assert (dest / "args.txt").read_text() == "https://www.tiktok.com/@a/video/123|4321"


async def test_runner_maps_worker_error_frame(tmp_path: Path):
    with pytest.raises(DownloadError) as raised:
        await _runner().run_worker_download(
            "https://www.tiktok.com/@a/video/123",
            tmp_path / "work",
            100,
            timeout_seconds=10,
            command=_script(tmp_path, ERROR_SCRIPT),
            memory_limit_mb=0,
        )
    assert raised.value.code == "PRIVATE_OR_UNAVAILABLE"
    assert raised.value.message == "privado"


async def test_runner_rejects_result_outside_work_dir(tmp_path: Path):
    with pytest.raises(DownloadError) as raised:
        await _runner().run_worker_download(
            "https://www.tiktok.com/@a/video/123",
            tmp_path / "work",
            100,
            timeout_seconds=10,
            command=_script(tmp_path, OUTSIDE_SCRIPT),
            memory_limit_mb=0,
        )
    assert raised.value.code == "DOWNLOAD_FAILED"


async def test_runner_maps_crashed_worker_to_download_failed(tmp_path: Path):
    with pytest.raises(DownloadError) as raised:
        await _runner().run_worker_download(
            "https://www.tiktok.com/@a/video/123",
            tmp_path / "work",
            100,
            timeout_seconds=10,
            command=_script(tmp_path, CRASH_SCRIPT),
            memory_limit_mb=0,
        )
    assert raised.value.code == "DOWNLOAD_FAILED"


async def test_runner_timeout_kills_worker_process_tree(tmp_path: Path):
    dest = tmp_path / "work"
    started = time.monotonic()
    with pytest.raises(DownloadError) as raised:
        await _runner().run_worker_download(
            "https://www.tiktok.com/@a/video/123",
            dest,
            100,
            timeout_seconds=2.0,
            command=_script(tmp_path, SLEEP_SCRIPT),
            memory_limit_mb=0,
        )
    assert raised.value.code == "TIMEOUT"
    assert time.monotonic() - started < 8
    pids = [int(value) for value in (dest / "pids.txt").read_text().split()]
    assert len(pids) == 2
    assert await _wait_pids_dead(pids)


async def test_runner_cancel_kills_worker_process_tree(tmp_path: Path):
    dest = tmp_path / "work"
    cancel_event = threading.Event()
    task = asyncio.create_task(
        _runner().run_worker_download(
            "https://www.tiktok.com/@a/video/123",
            dest,
            100,
            timeout_seconds=30,
            cancel_event=cancel_event,
            command=_script(tmp_path, SLEEP_SCRIPT),
            memory_limit_mb=0,
        )
    )
    try:
        pid_file = dest / "pids.txt"
        for _ in range(100):
            if pid_file.exists():
                break
            await asyncio.sleep(0.05)
        assert pid_file.exists()
        pids = [int(value) for value in pid_file.read_text().split()]
        cancelled_at = time.monotonic()
        cancel_event.set()
        with pytest.raises(DownloadError) as raised:
            await asyncio.wait_for(task, timeout=6)
        assert raised.value.code == "CANCELLED"
        assert time.monotonic() - cancelled_at < 5
        assert await _wait_pids_dead(pids)
    finally:
        cancel_event.set()
        if not task.done():
            await asyncio.gather(task, return_exceptions=True)


async def test_runner_enforces_memory_limit_when_monitor_reports_high(tmp_path: Path, monkeypatch):
    from app import runner

    monkeypatch.setattr(runner, "process_tree_rss_mb", lambda _pid: 120.0)
    readings: list[float | None] = []
    with pytest.raises(DownloadError) as raised:
        await runner.run_worker_download(
            "https://www.tiktok.com/@a/video/123",
            tmp_path / "work",
            100,
            timeout_seconds=10,
            command=_script(tmp_path, SLEEP_SCRIPT),
            memory_limit_mb=64,
            on_memory=readings.append,
        )
    assert raised.value.code == "RESOURCE_LIMIT"
    assert readings == [120.0]


@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs /proc RSS")
async def test_runner_kills_worker_over_memory_limit(tmp_path: Path):
    memory_readings: list[float | None] = []
    started = time.monotonic()
    with pytest.raises(DownloadError) as raised:
        await _runner().run_worker_download(
            "https://www.tiktok.com/@a/video/123",
            tmp_path / "work",
            100,
            timeout_seconds=15,
            command=_script(tmp_path, MEMORY_SCRIPT),
            memory_limit_mb=40,
            on_memory=memory_readings.append,
        )
    assert raised.value.code == "RESOURCE_LIMIT"
    assert time.monotonic() - started < 10
    assert memory_readings and memory_readings[-1] is not None
    assert memory_readings[-1] > 40
