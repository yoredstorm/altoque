from __future__ import annotations

from pathlib import Path

import pytest
import yt_dlp

from app import downloader

YOUTUBE_SHORT = "https://www.youtube.com/shorts/BhZRoQxrUzM"
TIKTOK_URL = "https://www.tiktok.com/@scout/video/7212345678901234567"


def test_youtube_attempts_include_ipv4_and_alternative_clients():
    attempts = getattr(downloader, "YOUTUBE_ATTEMPTS")
    labels = [label for label, _opts in attempts]
    assert labels[0] == "default"
    assert "ipv4" in labels
    ipv4 = dict(attempts)["ipv4"]
    assert ipv4.get("source_address") == "0.0.0.0"
    alt = dict(attempts)["alt-clients-ipv4"]
    assert alt.get("source_address") == "0.0.0.0"
    clients = alt.get("extractor_args", {}).get("youtube", {}).get("player_client")
    assert clients
    assert "web_embedded" in clients
    assert "android_vr" in clients
    no_webpage = dict(attempts)["web_embedded-no-webpage"]
    youtube_args = no_webpage.get("extractor_args", {}).get("youtube", {})
    assert youtube_args.get("player_skip") == ["webpage"]
    assert youtube_args.get("player_client") == ["web_embedded"]


def test_map_extract_error_maps_youtube_unavailable_to_platform_blocked():
    error = RuntimeError(
        "ERROR: [youtube] BhZRoQxrUzM: Video unavailable. This content isn’t available."
    )
    mapped = downloader._map_extract_error(error)
    assert mapped.code == "PLATFORM_BLOCKED"
    assert "bloqueo" in mapped.message.lower()


def test_youtube_unavailable_retries_with_ipv4_strategy_and_cleans_partial(
    tmp_path: Path, monkeypatch, altoque_logs
):
    dest = tmp_path / "dl"
    dest.mkdir()
    calls: list[dict] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            calls.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            out_dir = Path(self.opts["outtmpl"]).parent
            if len(calls) == 1:
                (out_dir / "partial.mp4").write_bytes(b"partial")
                raise RuntimeError(
                    "ERROR: [youtube] BhZRoQxrUzM: Video unavailable. This content isn’t available."
                )
            (out_dir / "clip.mp4").write_bytes(b"video")
            return {"id": "BhZRoQxrUzM", "title": "Clip", "duration": 1}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})

    result = downloader.download_media(YOUTUBE_SHORT, dest, 1024 * 1024)

    assert len(calls) == 2
    assert "source_address" not in calls[0]
    assert calls[1]["source_address"] == "0.0.0.0"
    assert not (dest / "partial.mp4").exists()
    assert result.path == dest / "clip.mp4"
    assert result.filename == "Clip.mp4"
    assert any(
        "youtube.attempt_failed" in record.getMessage() and "default" in record.getMessage()
        for record in altoque_logs.records
    )


def test_youtube_fallback_uses_alternative_clients_when_ipv4_fails(
    tmp_path: Path, monkeypatch
):
    dest = tmp_path / "dl"
    dest.mkdir()
    calls: list[dict] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            calls.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            out_dir = Path(self.opts["outtmpl"]).parent
            if len(calls) < 3:
                raise RuntimeError(
                    "ERROR: [youtube] BhZRoQxrUzM: Video unavailable. This content isn’t available."
                )
            (out_dir / "clip.mp4").write_bytes(b"video")
            return {"id": "BhZRoQxrUzM", "title": "Clip", "duration": 1}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})

    result = downloader.download_media(YOUTUBE_SHORT, dest, 1024 * 1024)

    assert len(calls) == 3
    extractor_args = calls[2].get("extractor_args", {})
    clients = extractor_args.get("youtube", {}).get("player_client")
    assert clients == ["web_embedded", "tv_simply", "android_vr", "mweb"]
    assert result.path == dest / "clip.mp4"


def test_non_youtube_error_does_not_try_youtube_fallbacks(tmp_path: Path, monkeypatch):
    dest = tmp_path / "dl"
    dest.mkdir()
    calls: list[dict] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            calls.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            raise RuntimeError("ERROR: Video unavailable. This content isn’t available.")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})

    with pytest.raises(downloader.DownloadError) as raised:
        downloader.download_media(TIKTOK_URL, dest, 1024 * 1024)

    assert len(calls) == 1
    assert raised.value.code == "PLATFORM_BLOCKED"


def test_youtube_non_blocking_error_does_not_try_fallbacks(tmp_path: Path, monkeypatch):
    dest = tmp_path / "dl"
    dest.mkdir()
    calls: list[dict] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            calls.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            raise RuntimeError("read timed out")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)

    with pytest.raises(downloader.DownloadError) as raised:
        downloader.download_media(YOUTUBE_SHORT, dest, 1024 * 1024)

    assert len(calls) == 1
    assert raised.value.code == "DOWNLOAD_FAILED"


def test_youtube_429_jumps_to_web_embedded_without_webpage(
    tmp_path: Path, monkeypatch, altoque_logs
):
    dest = tmp_path / "dl"
    dest.mkdir()
    calls: list[dict] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            calls.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            out_dir = Path(self.opts["outtmpl"]).parent
            if len(calls) == 1:
                self.opts["logger"].warning(
                    "[youtube] BhZRoQxrUzM: Unable to download webpage: HTTP Error 429: Too Many Requests"
                )
                raise RuntimeError(
                    "ERROR: [youtube] BhZRoQxrUzM: This content isn’t available."
                )
            (out_dir / "clip.mp4").write_bytes(b"video")
            return {"id": "BhZRoQxrUzM", "title": "Clip", "duration": 1}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})

    result = downloader.download_media(YOUTUBE_SHORT, dest, 1024 * 1024)

    assert len(calls) == 2
    second = calls[1]
    youtube_args = second.get("extractor_args", {}).get("youtube", {})
    assert youtube_args.get("player_skip") == ["webpage"]
    assert youtube_args.get("player_client") == ["web_embedded"]
    assert result.path == dest / "clip.mp4"
    assert any("youtube.rate_limited" in record.getMessage() for record in altoque_logs.records)


def test_youtube_429_when_all_strategies_fail_is_platform_blocked_without_more_retries(
    tmp_path: Path, monkeypatch
):
    dest = tmp_path / "dl"
    dest.mkdir()
    calls: list[dict] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            calls.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            self.opts["logger"].warning(
                "[youtube] BhZRoQxrUzM: Unable to download webpage: HTTP Error 429: Too Many Requests"
            )
            if len(calls) == 1:
                raise RuntimeError(
                    "ERROR: [youtube] BhZRoQxrUzM: This content isn’t available."
                )
            raise RuntimeError(
                "ERROR: [youtube] BhZRoQxrUzM: Sign in to confirm you're not a bot"
            )

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})

    with pytest.raises(downloader.DownloadError) as raised:
        downloader.download_media(YOUTUBE_SHORT, dest, 1024 * 1024)

    assert len(calls) == 2
    assert raised.value.code == "PLATFORM_BLOCKED"
    assert "429" in raised.value.message
