from pathlib import Path
import threading
import time

from fastapi.testclient import TestClient

from app.config import settings
from app.downloader import DownloadResult
from app.main import create_app

TIKTOK = "https://www.tiktok.com/@scout/video/7212345678901234567"


def _ok(url: str, dest: Path) -> DownloadResult:
    target = dest / "clip.mp4"
    target.write_bytes(b"job-bytes")
    return DownloadResult(path=target, filename="clip.mp4", media_type="video/mp4")


def _client(tmp_path: Path, downloader) -> TestClient:
    return TestClient(
        create_app(
            download_root=tmp_path,
            downloader=downloader,
            rate_limit="100/minute",
            dns_check=False,
        )
    )


def _wait_status(client: TestClient, job_id: str, token: str, wanted: set[str], timeout: float = 2) -> dict:
    deadline = time.time() + timeout
    payload = {}
    while time.time() < deadline:
        payload = client.get(f"/api/jobs/{job_id}", params={"token": token}).json()
        if payload.get("status") in wanted:
            return payload
        time.sleep(0.05)
    return payload


def test_second_browser_on_same_ip_waits_in_queue(tmp_path: Path):
    gate = threading.Event()

    def gated(url: str, dest: Path) -> DownloadResult:
        gate.wait(3)
        return _ok(url, dest)

    with _client(tmp_path, gated) as client:
        first = client.post("/api/jobs", json={"url": TIKTOK, "browser_id": "browser-aaa"}).json()
        _wait_status(client, first["id"], first["token"], {"ANALYZING", "DOWNLOADING", "PROCESSING"})
        second = client.post("/api/jobs", json={"url": TIKTOK, "browser_id": "browser-bbb"}).json()
        waiting = _wait_status(client, second["id"], second["token"], {"QUEUED"})
        assert waiting["status"] == "QUEUED"
        assert waiting["queuePosition"] == 1
        gate.set()
        ready = _wait_status(client, second["id"], second["token"], {"READY", "FAILED"}, timeout=3)
        assert ready["status"] == "READY"
        assert "queuePosition" not in ready


def test_same_browser_cannot_start_two_jobs(tmp_path: Path):
    gate = threading.Event()

    def gated(url: str, dest: Path) -> DownloadResult:
        gate.wait(3)
        return _ok(url, dest)

    with _client(tmp_path, gated) as client:
        first = client.post("/api/jobs", json={"url": TIKTOK, "browser_id": "browser-aaa"})
        assert first.status_code == 200
        second = client.post("/api/jobs", json={"url": TIKTOK, "browser_id": "browser-aaa"})
        gate.set()
        assert second.status_code == 429
        assert second.json()["error"] == "BUSY"


def test_queue_rejects_when_waiting_slots_are_full(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "max_queued_jobs", 1)
    monkeypatch.setattr(settings, "max_concurrent_jobs", 1)
    monkeypatch.setattr(settings, "max_jobs_per_ip", 12)
    gate = threading.Event()

    def gated(url: str, dest: Path) -> DownloadResult:
        gate.wait(3)
        return _ok(url, dest)

    with _client(tmp_path, gated) as client:
        first = client.post("/api/jobs", json={"url": TIKTOK, "browser_id": "browser-aaa"})
        first_body = first.json()
        _wait_status(client, first_body["id"], first_body["token"], {"ANALYZING", "DOWNLOADING", "PROCESSING"})
        second = client.post("/api/jobs", json={"url": TIKTOK, "browser_id": "browser-bbb"})
        third = client.post("/api/jobs", json={"url": TIKTOK, "browser_id": "browser-ccc"})
        gate.set()
        assert first.status_code == 200
        assert second.status_code == 200
        assert third.status_code == 429
        assert third.json()["message"] == "Hay demasiadas descargas en espera."
