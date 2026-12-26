from __future__ import annotations

import os
import sys
import textwrap
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

TIKTOK_URL = "https://www.tiktok.com/@scout/video/7212345678901234567"

OK_WORKER = """
import json, sys
from pathlib import Path
dest = Path(sys.argv[2])
print(json.dumps({"type": "progress", "message": "Descargando...", "percent": 50}), flush=True)
target = dest / "clip.mp4"
target.write_bytes(b"worker-bytes")
print(json.dumps({
    "type": "result", "path": str(target), "filename": "clip.mp4",
    "media_type": "video/mp4", "partial": False, "note": None,
}), flush=True)
"""

SLEEP_WORKER = """
import json, os, subprocess, sys, time
from pathlib import Path
dest = Path(sys.argv[2])
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
(dest / "pids.txt").write_text(f"{os.getpid()}\\n{child.pid}")
print(json.dumps({"type": "progress", "message": "Descargando...", "percent": 10}), flush=True)
time.sleep(60)
"""


def _worker_command(tmp_path: Path, body: str) -> list[str]:
    script = tmp_path / "fake_worker.py"
    script.write_text(textwrap.dedent(body), encoding="utf-8")
    return [sys.executable, "-u", str(script)]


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

    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        exit_code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
        return exit_code.value == 259
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _wait_pids_dead(pids: list[int], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(_pid_alive(pid) for pid in pids):
            return True
        time.sleep(0.05)
    return False


def test_job_uses_worker_subprocess_and_serves_file(tmp_path: Path):
    root = tmp_path / "root"
    app = create_app(
        download_root=root,
        rate_limit="100/minute",
        dns_check=False,
        worker_command=_worker_command(tmp_path, OK_WORKER),
    )
    with TestClient(app) as client:
        created = client.post("/api/jobs", json={"url": TIKTOK_URL})
        assert created.status_code == 200
        job_id = created.json()["id"]
        token = created.json()["token"]
        with client.stream(
            "GET", f"/api/jobs/{job_id}/events", params={"token": token}
        ) as events:
            body = "".join(events.iter_text())
        assert "READY" in body
        file_response = client.get(f"/api/jobs/{job_id}/file", params={"token": token})
        assert file_response.status_code == 200
        assert file_response.content == b"worker-bytes"


def test_cancel_job_kills_worker_subprocess_and_cleans_work_dir(tmp_path: Path):
    root = tmp_path / "root"
    app = create_app(
        download_root=root,
        rate_limit="100/minute",
        dns_check=False,
        worker_command=_worker_command(tmp_path, SLEEP_WORKER),
    )
    with TestClient(app) as client:
        created = client.post("/api/jobs", json={"url": TIKTOK_URL})
        assert created.status_code == 200
        job_id = created.json()["id"]
        token = created.json()["token"]
        work_root = root / "altoque"
        pid_file = work_root / job_id / "item-1" / "pids.txt"
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not pid_file.exists():
            time.sleep(0.05)
        assert pid_file.exists()
        pids = [int(value) for value in pid_file.read_text().split()]
        assert len(pids) == 2

        cancelled_at = time.monotonic()
        cancelled = client.post(f"/api/jobs/{job_id}/cancel", params={"token": token})
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "CANCELLED"
        assert time.monotonic() - cancelled_at < 5
        assert _wait_pids_dead(pids)

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and (work_root / job_id).exists():
            time.sleep(0.05)
        assert not (work_root / job_id).exists()
