import asyncio
import base64
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from app import preview
from app.downloader import DownloadResult, DownloadArtifact
from app.main import create_app


def test_poster_generation_is_bounded(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg unavailable")
    # A deliberately small synthetic PPM, converted to a local PNG.
    import subprocess
    ppm = tmp_path / "photo.ppm"
    ppm.write_bytes(b"P6\n320 240\n255\n" + b"\xf0\x40\x80" * (320 * 240))
    png = tmp_path / "photo.png"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(ppm), str(png)], check=True)
    poster = asyncio.run(preview.make_poster(png))
    assert poster and poster.startswith("data:image/jpeg;base64,")
    data = base64.b64decode(poster.split(",", 1)[1])
    assert data.startswith(b"\xff\xd8") and len(data) <= preview.MAX_POSTER_BYTES
    bad = tmp_path / "invalid.mp4"
    bad.write_bytes(b"not media")
    assert asyncio.run(preview.make_poster(bad)) is None


def test_only_first_and_large_media_receive_posters(tmp_path, monkeypatch):
    calls = []
    async def fake(path):
        calls.append(path)
        return "data:image/jpeg;base64,abc"
    monkeypatch.setattr(preview, "make_poster", fake)
    artifacts = []
    for i, size in enumerate([1, 1, 20, 20, 20, 20]):
        p = tmp_path / f"{i}.png"
        p.write_bytes(b"x"*size)
        artifacts.append(DownloadArtifact(p,p.name,"image/png"))
    posters = asyncio.run(preview.build_posters(artifacts,10))
    assert list(posters) == [1,3,4,5]
    assert len(calls) == 4


def test_preview_is_opt_in_and_token_protected(tmp_path, monkeypatch):
    async def fake_posters(*_):
        return {1: "data:image/jpeg;base64,YQ=="}
    monkeypatch.setattr("app.main.build_posters",fake_posters)
    def fake_downloader(url,dest):
        path=dest/"foto.jpg"
        path.write_bytes(b"image")
        return DownloadResult(path,path.name,"image/jpeg")
    app=create_app(download_root=tmp_path,downloader=fake_downloader,rate_limit="100/minute",dns_check=False)
    url="https://www.instagram.com/p/AbCdEf123/"
    with TestClient(app) as client:
        job=client.post("/api/jobs?preview=true",json={"url":url}).json()
        endpoint="/api/jobs/"+job["id"]
        auth={"token":job["token"]}
        response=client.get(endpoint+"/events",params=auth)
        assert "data:image/jpeg;base64,YQ==" in response.text
        assert client.get(endpoint,params={"token":"wrong"}).status_code==401
        assert client.get(endpoint+"/file",params=auth).content==b"image"
        job=client.post("/api/jobs",json={"url":url}).json()
        response=client.get("/api/jobs/"+job["id"]+"/events",params={"token":job["token"]})
        assert "posters" not in response.text
