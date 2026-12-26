from pathlib import Path

from fastapi.testclient import TestClient

from app.downloader import DownloadResult
from app.main import create_app


def _client(tmp_path: Path, downloader=None) -> TestClient:
    app = create_app(
        download_root=tmp_path,
        downloader=downloader,
        rate_limit="100/minute",
        dns_check=False,
    )
    return TestClient(app)


def test_health_ok(tmp_path: Path):
    client = _client(tmp_path)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_download_rejects_unsupported_host(tmp_path: Path):
    client = _client(tmp_path)
    response = client.post("/api/download", json={"url": "https://example.com/video"})
    assert response.status_code == 400
    body = response.json()
    assert body["error"] == "UNSUPPORTED_HOST"
    assert "message" in body


def test_download_rejects_missing_url(tmp_path: Path):
    client = _client(tmp_path)
    response = client.post("/api/download", json={})
    assert response.status_code == 422


def test_download_rejects_youtube_with_clear_message(tmp_path: Path):
    def should_not_run(url: str, dest: Path) -> DownloadResult:
        raise AssertionError("El downloader no debe ejecutarse para YouTube")

    client = _client(tmp_path, downloader=should_not_run)
    response = client.post(
        "/api/download",
        json={"url": "https://www.youtube.com/shorts/abcdefghijk"},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"] == "UNSUPPORTED_HOST"
    assert "YouTube" in body["message"]
    assert "disponible" in body["message"]


def test_download_returns_file_from_downloader(tmp_path: Path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"fake-video-bytes")

    def fake_downloader(url: str, dest: Path) -> DownloadResult:
        assert "tiktok.com" in url
        target = dest / "clip.mp4"
        target.write_bytes(media.read_bytes())
        return DownloadResult(
            path=target,
            filename="clip.mp4",
            media_type="video/mp4",
        )

    client = _client(tmp_path, downloader=fake_downloader)
    response = client.post(
        "/api/download",
        json={"url": "https://www.tiktok.com/@scout/video/7212345678901234567"},
    )
    assert response.status_code == 200
    assert response.content == b"fake-video-bytes"
    assert "clip.mp4" in response.headers["content-disposition"]


def test_download_cleans_temp_files_after_response(tmp_path: Path):
    created: list[Path] = []

    def fake_downloader(url: str, dest: Path) -> DownloadResult:
        target = dest / "photo.jpg"
        target.write_bytes(b"jpeg-bytes")
        created.append(dest)
        return DownloadResult(
            path=target,
            filename="photo.jpg",
            media_type="image/jpeg",
        )

    client = _client(tmp_path, downloader=fake_downloader)
    response = client.post(
        "/api/download",
        json={"url": "https://www.instagram.com/p/AbCdEf123/"},
    )
    assert response.status_code == 200
    assert created
    assert not created[0].exists()


def test_cors_exposes_content_disposition(tmp_path: Path):
    def fake_downloader(url: str, dest: Path) -> DownloadResult:
        target = dest / "clip.mp4"
        target.write_bytes(b"fake-video-bytes")
        return DownloadResult(
            path=target,
            filename="clip.mp4",
            media_type="video/mp4",
        )

    client = _client(tmp_path, downloader=fake_downloader)
    response = client.post(
        "/api/download",
        json={"url": "https://www.tiktok.com/@scout/video/7212345678901234567"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 200
    exposed = response.headers.get("access-control-expose-headers", "")
    assert "content-disposition" in exposed.lower()


def test_job_reports_progress_and_serves_file(tmp_path: Path):
    def fake_downloader(url: str, dest: Path) -> DownloadResult:
        target = dest / "clip.mp4"
        target.write_bytes(b"job-bytes")
        return DownloadResult(path=target, filename="clip.mp4", media_type="video/mp4")

    with _client(tmp_path, downloader=fake_downloader) as client:
        created = client.post(
            "/api/jobs",
            json={"url": "https://www.tiktok.com/@scout/video/7212345678901234567"},
        )
        assert created.status_code == 200
        job_id = created.json()["id"]
        token = created.json()["token"]

        with client.stream("GET", f"/api/jobs/{job_id}/events", params={"token": token}) as events:
            body = "".join(events.iter_text())
        assert "READY" in body

        file_response = client.get(f"/api/jobs/{job_id}/file", params={"token": token})
        assert file_response.status_code == 200
        assert file_response.content == b"job-bytes"


def test_download_maps_private_content_error(tmp_path: Path):
    from app.downloader import DownloadError

    def fake_downloader(url: str, dest: Path) -> DownloadResult:
        raise DownloadError("PRIVATE_OR_UNAVAILABLE", "Este contenido no es publico.")

    client = _client(tmp_path, downloader=fake_downloader)
    response = client.post(
        "/api/download",
        json={"url": "https://www.instagram.com/p/AbCdEf123/"},
    )
    assert response.status_code == 404
    assert response.json()["error"] == "PRIVATE_OR_UNAVAILABLE"
