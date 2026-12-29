from pathlib import Path
import threading

from fastapi.testclient import TestClient

from app.downloader import DownloadError, DownloadResult
from app.main import create_app
from app.netguard import assert_public_destination
from app.url_guard import UrlGuardError, extract_and_validate_url


def _client(tmp_path: Path, downloader=None) -> TestClient:
    return TestClient(
        create_app(
            download_root=tmp_path,
            downloader=downloader,
            rate_limit="100/minute",
            dns_check=False,
        )
    )


def _ok_downloader(url: str, dest: Path) -> DownloadResult:
    target = dest / "clip.mp4"
    target.write_bytes(b"job-bytes")
    return DownloadResult(path=target, filename="clip.mp4", media_type="video/mp4")


def test_job_emits_intermediate_events_before_ready(tmp_path: Path):
    with _client(tmp_path, _ok_downloader) as client:
        created = client.post(
            "/api/jobs",
            json={"url": "https://www.tiktok.com/@scout/video/7212345678901234567"},
        )
        token = created.json()["token"]
        job_id = created.json()["id"]
        with client.stream("GET", f"/api/jobs/{job_id}/events", params={"token": token}) as events:
            body = "".join(events.iter_text())
        assert "ANALYZING" in body or "DOWNLOADING" in body
        assert "READY" in body
        ready_at = body.find("READY")
        intermediate_at = min(
            [index for index in (body.find("ANALYZING"), body.find("DOWNLOADING")) if index >= 0]
        )
        assert intermediate_at < ready_at


def test_job_events_reject_invalid_token(tmp_path: Path):
    client = _client(tmp_path, _ok_downloader)
    created = client.post(
        "/api/jobs",
        json={"url": "https://www.tiktok.com/@scout/video/7212345678901234567"},
    )
    job_id = created.json()["id"]
    response = client.get(f"/api/jobs/{job_id}/events", params={"token": "wrong-token"})
    assert response.status_code == 401


def test_idempotent_job_reuse(tmp_path: Path):
    client = _client(tmp_path, _ok_downloader)
    payload = {
        "url": "https://www.tiktok.com/@scout/video/7212345678901234567",
        "request_id": "request-1234",
    }
    first = client.post("/api/jobs", json=payload)
    second = client.post("/api/jobs", json=payload)
    assert first.json()["id"] == second.json()["id"]
    assert second.json()["reused"] is True


def test_cancel_job(tmp_path: Path):
    gate = threading.Event()

    def gated(url: str, dest: Path) -> DownloadResult:
        gate.wait(2)
        return _ok_downloader(url, dest)

    client = _client(tmp_path, gated)
    created = client.post(
        "/api/jobs",
        json={"url": "https://www.tiktok.com/@scout/video/7212345678901234567"},
    )
    job_id = created.json()["id"]
    token = created.json()["token"]
    cancelled = client.post(f"/api/jobs/{job_id}/cancel", params={"token": token})
    gate.set()
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"


def test_permanent_error_is_not_retried_into_success(tmp_path: Path):
    calls = {"count": 0}

    def private(url: str, dest: Path) -> DownloadResult:
        calls["count"] += 1
        raise DownloadError("PRIVATE_OR_UNAVAILABLE", "privado")

    client = _client(tmp_path, private)
    response = client.post(
        "/api/download",
        json={"url": "https://www.instagram.com/p/AbCdEf123/"},
    )
    assert response.status_code == 404
    assert calls["count"] == 1


def test_missing_audio_format_is_not_retried(tmp_path: Path):
    calls = {"count": 0}

    def no_audio(url: str, dest: Path) -> DownloadResult:
        calls["count"] += 1
        raise DownloadError(
            "NO_AUDIO_FORMAT",
            "No se encontro un formato descargable con audio.",
        )

    client = _client(tmp_path, no_audio)
    response = client.post(
        "/api/download",
        json={"url": "https://www.instagram.com/reel/DhhAmnph623/"},
    )
    assert response.status_code == 502
    assert calls["count"] == 1
    assert "audio" in response.json()["message"].lower()


def test_platform_blocked_is_not_retried(tmp_path: Path):
    calls = {"count": 0}

    def blocked(url: str, dest: Path) -> DownloadResult:
        calls["count"] += 1
        raise DownloadError("PLATFORM_BLOCKED", "YouTube limito las descargas (HTTP 429)")

    client = _client(tmp_path, blocked)
    response = client.post(
        "/api/download",
        json={"url": "https://www.tiktok.com/@scout/video/7212345678901234567"},
    )
    assert response.status_code == 503
    assert calls["count"] == 1


def test_rejects_profile_urls():
    try:
        extract_and_validate_url("https://www.instagram.com/nasa/")
        raised = False
    except UrlGuardError as exc:
        raised = True
        assert exc.code == "INVALID_URL"
    assert raised


def test_strips_tracking_params():
    url = extract_and_validate_url(
        "https://www.instagram.com/reel/AbCdEf123/?igsh=abc&utm_source=share"
    )
    assert "igsh" not in url
    assert "utm_source" not in url


def test_ssrf_blocks_loopback_resolution(monkeypatch):
    def fake_getaddrinfo(*_args, **_kwargs):
        return [(None, None, None, None, ("127.0.0.1", 443))]

    monkeypatch.setattr("app.netguard.socket.getaddrinfo", fake_getaddrinfo)
    try:
        assert_public_destination("https://www.tiktok.com/@scout/video/1")
        blocked = False
    except UrlGuardError:
        blocked = True
    assert blocked


def test_one_time_transfer(tmp_path):
    with _client(tmp_path, _ok_downloader) as client:
        result = client.post("/api/jobs", json={
            "url": "https://www.instagram.com/p/AbCdEf123/", "handoff": True
        }).json()
        base = "/api/jobs/" + result["id"]
        auth = {"token": result["token"]}
        client.get(base + "/events", params=auth)
        assert client.get(base + "/file", params=auth).content == b"job-bytes"
        assert client.post(base + "/transfer", data={"token": "wrong"}).status_code == 401
        def issue():
            return {"key": client.post(base + "/transfer", data=auth).json()["key"]}
        key = issue()
        client.post(base + "/transfer", data={**auth, "revoke": "true"})
        assert client.post(base + "/receive", data=key).is_error
        key = issue()
        assert client.post(base + "/receive", data=key).content == b"job-bytes"
        assert client.post(base + "/receive", data=key).is_error
