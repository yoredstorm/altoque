from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from app.downloader import DownloadError, DownloadResult
from app import worker


def test_run_worker_emits_progress_and_result(tmp_path: Path, monkeypatch):
    target = tmp_path / "clip.mp4"
    target.write_bytes(b"video")

    def fake_download(url, dest, max_bytes, progress=None, cancel_event=None):
        assert url == "https://www.tiktok.com/@a/video/1"
        assert dest == tmp_path
        assert max_bytes == 1234
        progress("Descargando...", 55)
        return DownloadResult(path=target, filename="clip.mp4", media_type="video/mp4")

    monkeypatch.setattr(worker, "download_media", fake_download)
    events: list[dict] = []

    code = worker.run_worker(
        "https://www.tiktok.com/@a/video/1",
        tmp_path,
        1234,
        events.append,
    )

    assert code == 0
    assert {"type": "progress", "message": "Descargando...", "percent": 55} in events
    final = events[-1]
    assert final["type"] == "result"
    assert final["filename"] == "clip.mp4"
    assert final["media_type"] == "video/mp4"
    assert final["partial"] is False


def test_run_worker_emits_download_error_frame(tmp_path: Path, monkeypatch):
    def fake_download(url, dest, max_bytes, progress=None, cancel_event=None):
        raise DownloadError("PRIVATE_OR_UNAVAILABLE", "contenido privado")

    monkeypatch.setattr(worker, "download_media", fake_download)
    events: list[dict] = []

    code = worker.run_worker("https://www.tiktok.com/@a/video/1", tmp_path, 10, events.append)

    assert code == 1
    assert events[-1] == {
        "type": "error",
        "code": "PRIVATE_OR_UNAVAILABLE",
        "message": "contenido privado",
    }


def test_run_worker_hides_unexpected_exception_details(tmp_path: Path, monkeypatch):
    def fake_download(url, dest, max_bytes, progress=None, cancel_event=None):
        raise RuntimeError("secret path C:/internal")

    monkeypatch.setattr(worker, "download_media", fake_download)
    events: list[dict] = []

    code = worker.run_worker("https://www.tiktok.com/@a/video/1", tmp_path, 10, events.append)

    assert code == 1
    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == "DOWNLOAD_FAILED"
    assert "secret" not in events[-1]["message"]


def test_worker_cli_emits_protocol_error_when_arguments_missing():
    backend_dir = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(backend_dir)
    completed = subprocess.run(
        [sys.executable, "-m", "app.worker"],
        capture_output=True,
        text=True,
        timeout=15,
        env=env,
    )
    assert completed.returncode == 2
    payload = json.loads(completed.stdout.strip())
    assert payload["type"] == "error"
    assert payload["code"] == "DOWNLOAD_FAILED"


def test_run_worker_emits_all_carousel_files_in_result(tmp_path: Path, monkeypatch):
    from app.downloader import DownloadArtifact

    targets = []
    for index in (1, 2):
        target = tmp_path / f"foto-{index}.jpg"
        target.write_bytes(b"img")
        targets.append(
            DownloadArtifact(
                path=target, filename=f"foto-{index}.jpg", media_type="image/jpeg"
            )
        )

    def fake_download(url, dest, max_bytes, progress=None, cancel_event=None):
        return DownloadResult(
            path=targets[0].path,
            filename=targets[0].filename,
            media_type=targets[0].media_type,
            files=targets,
        )

    monkeypatch.setattr(worker, "download_media", fake_download)
    events: list[dict] = []
    worker.run_worker("https://www.instagram.com/p/AbCdEf123/", tmp_path, 100, events.append)
    result = events[-1]
    assert result["type"] == "result"
    assert [item["filename"] for item in result["files"]] == ["foto-1.jpg", "foto-2.jpg"]
