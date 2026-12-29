from __future__ import annotations

import json
import re
import sys
import textwrap
from pathlib import Path

import yt_dlp
from fastapi.testclient import TestClient

from app import downloader, image_fallback
from app.main import create_app

INSTAGRAM_URL = "https://www.instagram.com/p/AbCdEf123/"
STAMPED = re.compile(r"^.+-\d{8}-\d{6}(?:-\d{2})?\.[A-Za-z0-9]+$")


def assert_stamped(name: str, prefix: str, suffix: str, index: str | None = None) -> None:
    assert STAMPED.match(name)
    assert name.startswith(prefix)
    assert name.endswith(suffix)
    if index:
        assert name.endswith(f"-{index}{suffix}")


def test_downloader_returns_loose_files_instead_of_zip(tmp_path: Path, monkeypatch):
    dest = tmp_path / "dl"
    dest.mkdir()

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            out_dir = Path(self.opts["outtmpl"]).parent
            for name in ("a.jpg", "b.jpg", "c.jpg"):
                (out_dir / name).write_bytes(name.encode())
            return {"id": "AbCdEf123", "title": "Carrusel", "duration": 1}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})
    monkeypatch.setattr(downloader, "_instagram_public_video_fallback", lambda *_args, **_kwargs: None)

    result = downloader.download_media(INSTAGRAM_URL, dest, 1024 * 1024, progress=None)

    artifacts = result.artifacts()
    for item, index in zip(artifacts, ("01", "02", "03"), strict=True):
        assert_stamped(item.filename, "Carrusel-", ".jpg", index)
    assert [item.path for item in artifacts] == [
        dest / "a.jpg",
        dest / "b.jpg",
        dest / "c.jpg",
    ]
    assert all(item.path.exists() for item in artifacts)
    assert all(item.media_type == "image/jpeg" for item in artifacts)
    assert not list(dest.glob("*.zip"))
    assert result.path == dest / "a.jpg"
    assert_stamped(result.filename, "Carrusel-", ".jpg", "01")


def test_image_fallback_returns_loose_files_instead_of_zip(tmp_path: Path, monkeypatch):
    dest = tmp_path / "dl"
    dest.mkdir()
    image_urls = [
        "https://scontent.cdninstagram.com/v/t51/foto-1.jpg",
        "https://scontent.cdninstagram.com/v/t51/foto-2.jpg",
    ]
    monkeypatch.setattr(image_fallback, "_fetch_page", lambda _url: "<html></html>")
    monkeypatch.setattr(
        image_fallback, "extract_instagram_images", lambda _page, _url: image_urls
    )

    def fake_download(image_url, target, max_bytes, cancel_event=None):
        target.write_bytes(b"img")
        return 3

    monkeypatch.setattr(image_fallback, "_download_to_file", fake_download)

    result = image_fallback.download_public_images(INSTAGRAM_URL, dest, 1024)

    artifacts = result.artifacts()
    for item, index in zip(artifacts, ("01", "02"), strict=True):
        assert_stamped(item.filename, "al-toque-", ".jpg", index)
    assert all(item.path.exists() for item in artifacts)
    assert not list(dest.glob("*.zip"))
    assert result.partial is False
    assert result.files_recovered == 2
    assert result.files_total == 2


def test_job_serves_each_carousel_file_loose(tmp_path: Path):
    from app.downloader import DownloadArtifact, DownloadResult

    root = tmp_path / "root"

    def fake_downloader(url: str, dest: Path) -> DownloadResult:
        artifacts = []
        for index, label in enumerate(("uno", "dos"), start=1):
            target = dest / f"foto-{index}.jpg"
            target.write_bytes(label.encode())
            artifacts.append(
                DownloadArtifact(
                    path=target,
                    filename=f"foto-{index}.jpg",
                    media_type="image/jpeg",
                )
            )
        return DownloadResult(
            path=artifacts[0].path,
            filename=artifacts[0].filename,
            media_type=artifacts[0].media_type,
            files=artifacts,
        )

    app = create_app(
        download_root=root,
        downloader=fake_downloader,
        rate_limit="100/minute",
        dns_check=False,
    )
    with TestClient(app) as client:
        created = client.post("/api/jobs", json={"url": INSTAGRAM_URL})
        assert created.status_code == 200
        job_id = created.json()["id"]
        token = created.json()["token"]
        with client.stream(
            "GET", f"/api/jobs/{job_id}/events", params={"token": token}
        ) as events:
            body = "".join(events.iter_text())
        ready = None
        for line in body.splitlines():
            if line.startswith("data: "):
                payload = json.loads(line[6:])
                if payload.get("status") == "READY":
                    ready = payload
        assert ready is not None
        assert [item["filename"] for item in ready["files"]] == [
            "foto-1.jpg",
            "foto-2.jpg",
        ]
        assert [item["size"] for item in ready["files"]] == [3, 3]

        first = client.get(f"/api/jobs/{job_id}/files/1", params={"token": token})
        assert first.status_code == 200
        assert first.content == b"uno"
        assert "foto-1.jpg" in first.headers["content-disposition"]
        second = client.get(f"/api/jobs/{job_id}/files/2", params={"token": token})
        assert second.status_code == 200
        assert second.content == b"dos"
        assert "foto-2.jpg" in second.headers["content-disposition"]

        missing = client.get(f"/api/jobs/{job_id}/files/3", params={"token": token})
        assert missing.status_code in (400, 404, 410, 502)

        work_dir = root / "altoque" / job_id
        deadline = __import__("time").monotonic() + 3
        while __import__("time").monotonic() < deadline and work_dir.exists():
            __import__("time").sleep(0.05)
        assert not work_dir.exists()


def test_runner_accepts_multi_file_result_payload(tmp_path: Path, monkeypatch):
    from app import runner

    script = tmp_path / "multi_worker.py"
    script.write_text(
        textwrap.dedent(
            """
            import json, sys
            from pathlib import Path
            dest = Path(sys.argv[2])
            one = dest / "foto-1.jpg"
            two = dest / "foto-2.jpg"
            one.write_bytes(b"uno")
            two.write_bytes(b"dos")
            print(json.dumps({
                "type": "result",
                "path": str(one), "filename": "foto-1.jpg", "media_type": "image/jpeg",
                "partial": False, "note": None,
                "files": [
                    {"path": str(one), "filename": "foto-1.jpg", "media_type": "image/jpeg"},
                    {"path": str(two), "filename": "foto-2.jpg", "media_type": "image/jpeg"},
                ],
            }), flush=True)
            """
        ),
        encoding="utf-8",
    )

    result = __import__("asyncio").run(
        runner.run_worker_download(
            INSTAGRAM_URL,
            tmp_path / "work",
            100,
            timeout_seconds=10,
            command=[sys.executable, "-u", str(script)],
            memory_limit_mb=0,
        )
    )
    assert [item.filename for item in result.artifacts()] == ["foto-1.jpg", "foto-2.jpg"]
    assert [item.path.read_bytes() for item in result.artifacts()] == [b"uno", b"dos"]


def test_image_fallback_reports_real_partial_counts(tmp_path: Path, monkeypatch):
    dest = tmp_path / "dl"
    dest.mkdir()
    image_urls = [
        "https://scontent.cdninstagram.com/v/t51/foto-1.jpg",
        "https://scontent.cdninstagram.com/v/t51/foto-2.jpg",
        "https://scontent.cdninstagram.com/v/t51/foto-3.jpg",
    ]
    monkeypatch.setattr(image_fallback, "_fetch_page", lambda _url: "<html></html>")
    monkeypatch.setattr(
        image_fallback, "extract_instagram_images", lambda _page, _url: image_urls
    )

    def fake_download(image_url, target, max_bytes, cancel_event=None):
        if image_url.endswith("foto-2.jpg"):
            raise RuntimeError("missing")
        target.write_bytes(b"img")
        return 3

    monkeypatch.setattr(image_fallback, "_download_to_file", fake_download)

    result = image_fallback.download_public_images(INSTAGRAM_URL, dest, 1024)

    assert result.partial is True
    assert result.files_recovered == 2
    assert result.files_total == 3
    recovered = result.artifacts()
    assert_stamped(recovered[0].filename, "al-toque-", ".jpg", "01")
    assert_stamped(recovered[1].filename, "al-toque-", ".jpg", "03")
    assert result.missing == [2]
    requested = []

    def recover(url, target, *_args):
        requested.append(url)
        target.write_bytes(b"image")
        return 5

    monkeypatch.setattr(image_fallback, "_download_to_file", recover)
    retry = image_fallback.download_public_images(INSTAGRAM_URL, dest, 1024, retry_indices=result.missing)
    assert requested == [image_urls[1]]
    assert not retry.partial
