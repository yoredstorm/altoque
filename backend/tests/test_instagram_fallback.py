from __future__ import annotations

from pathlib import Path

import pytest
import yt_dlp

from app import downloader
from app.instagram_fallback import extract_instagram_progressive_video

REEL_URL = "https://www.instagram.com/reel/DhhAmnph623/"
VIDEO_URL = "https://instagram.fna.fbcdn.net/o1/v/t2/reel-audio.mp4"


def _page(*, code: str = "DhhAmnph623", has_audio: bool = True, video_url: str = VIDEO_URL) -> str:
    audio = "true" if has_audio else "false"
    return f"""
    <html><script type="application/json">
    {{
      "code": "{code}",
      "has_audio": {audio},
      "video_versions": [
        {{"type": 101, "url": "{video_url}"}}
      ],
      "user": {{
        "polaris_ordered_timeline_connection": {{
          "edges": [
            {{"node": {{"code": "OtherClip123", "video_versions": [{{"type": 101, "url": "https://instagram.fna.fbcdn.net/other.mp4"}}]}}}}
          ]
        }}
      }}
    }}
    </script></html>
    """


def test_extract_instagram_progressive_video_reads_matching_reel_with_audio():
    extracted = extract_instagram_progressive_video(_page(), REEL_URL)
    assert extracted is not None
    assert extracted["url"] == VIDEO_URL
    assert extracted["id"] == "DhhAmnph623"


def test_extract_instagram_progressive_video_rejects_reel_without_audio():
    assert extract_instagram_progressive_video(_page(has_audio=False), REEL_URL) is None


def test_extract_instagram_progressive_video_ignores_unrelated_timeline_clips():
    extracted = extract_instagram_progressive_video(_page(code="SomeoneElse"), REEL_URL)
    assert extracted is None


def test_extract_instagram_progressive_video_rejects_non_cdn_urls():
    extracted = extract_instagram_progressive_video(
        _page(video_url="https://evil.example/video.mp4"),
        REEL_URL,
    )
    assert extracted is None


def test_extract_instagram_progressive_video_reads_json_inside_javascript():
    page = f"""
    <html><script>
    window.__additionalData = {{"code":"DhhAmnph623","has_audio":true,"video_versions":[{{"type":101,"url":"{VIDEO_URL}"}}]}};
    </script></html>
    """
    extracted = extract_instagram_progressive_video(page, REEL_URL)
    assert extracted is not None
    assert extracted["url"] == VIDEO_URL


def test_download_public_instagram_video_fetches_with_curl_cffi(tmp_path: Path, monkeypatch):
    from app import instagram_fallback

    calls: list[dict] = []

    class FakeResponse:
        def __init__(self, *, text="", content=b"", status_code=200, headers=None):
            self.text = text
            self.content = content
            self.status_code = status_code
            self.headers = headers or {"Content-Type": "video/mp4"}

        def iter_content(self, chunk_size=65536):
            yield self.content

    def fake_get(url, **kwargs):
        calls.append({"url": url, **kwargs})
        if "fbcdn.net" in url or "cdninstagram.com" in url:
            return FakeResponse(content=b"mp4-bytes")
        return FakeResponse(text=_page(), headers={"Content-Type": "text/html"})

    monkeypatch.setattr(instagram_fallback, "_curl_get", fake_get)
    monkeypatch.setattr(instagram_fallback, "probe_media", lambda _path: {
        "streams": [
            {"codec_type": "video", "codec_name": "h264"},
            {"codec_type": "audio", "codec_name": "aac"},
        ]
    })
    monkeypatch.setattr(instagram_fallback, "_assert_fetch_target", lambda *_args, **_kwargs: None)

    result = instagram_fallback.download_public_instagram_video(REEL_URL, tmp_path, 1024 * 1024)

    assert calls, "expected curl_cffi fetches"
    assert any(call.get("impersonate") == "chrome" for call in calls)
    assert result.path.exists()
    assert result.path.read_bytes() == b"mp4-bytes"


def test_downloader_falls_back_to_public_instagram_video_when_formats_have_no_audio(
    tmp_path: Path, monkeypatch
):
    calls: list[str] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def _impersonate_target_available(self, _target):
            return True

        def extract_info(self, url, download=True):
            calls.append("ytdlp")
            raise RuntimeError(
                "ERROR: [Instagram] DhhAmnph623: Requested format is not available"
            )

    def fake_fallback(url, dest, max_bytes, cancel_event=None):
        calls.append("fallback")
        path = dest / "DhhAmnph623.mp4"
        path.write_bytes(b"video-with-audio")
        return downloader.DownloadResult(
            path=path,
            filename="Video_by_mbulbulby.mp4",
            media_type="video/mp4",
        )

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})
    monkeypatch.setattr(
        "app.instagram_fallback.download_public_instagram_video",
        fake_fallback,
    )
    monkeypatch.setattr(
        downloader,
        "_instagram_public_video_fallback",
        lambda url, dest, max_bytes, cancel_event, report, mode: fake_fallback(
            url, dest, max_bytes, cancel_event
        ),
    )

    result = downloader.download_media(REEL_URL, tmp_path, 1024 * 1024)

    assert calls == ["fallback"]
    assert result.path.exists()
    assert result.filename.endswith(".mp4")


def test_downloader_uses_ytdlp_when_instagram_public_video_is_unavailable(
    tmp_path: Path, monkeypatch
):
    calls: list[str] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            calls.append("ytdlp")
            out_dir = Path(self.opts["outtmpl"]).parent
            (out_dir / "clip.mp4").write_bytes(b"video")
            return {"id": "clip", "title": "clip", "duration": 1}

    def missing_fallback(*_args, **_kwargs):
        calls.append("fallback")
        return None

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})
    monkeypatch.setattr(
        downloader,
        "_instagram_public_video_fallback",
        missing_fallback,
    )

    result = downloader.download_media(REEL_URL, tmp_path, 1024 * 1024)

    assert calls == ["fallback", "ytdlp"]
    assert result.path.exists()


def test_downloader_does_not_use_instagram_video_fallback_for_tiktok(tmp_path: Path, monkeypatch):
    class FakeYDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            raise RuntimeError("ERROR: Requested format is not available")

    def boom(*_args, **_kwargs):
        raise AssertionError("instagram fallback should not run")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(
        "app.instagram_fallback.download_public_instagram_video",
        boom,
    )

    with pytest.raises(downloader.DownloadError) as error:
        downloader.download_media("https://www.tiktok.com/@a/video/1", tmp_path, 1024)

    assert error.value.code == "NO_AUDIO_FORMAT"
