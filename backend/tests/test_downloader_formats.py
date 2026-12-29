from __future__ import annotations

from pathlib import Path

import pytest
import yt_dlp
from yt_dlp import YoutubeDL

from app import downloader


def _fmt(
    format_id: str,
    vcodec: str | None,
    acodec: str | None = "aac",
    tbr: int = 1000,
    ext: str = "mp4",
    width: int = 1080,
    height: int = 1920,
) -> dict:
    return {
        "format_id": format_id,
        "url": f"https://example.invalid/{format_id}",
        "ext": ext,
        "vcodec": vcodec,
        "acodec": acodec,
        "tbr": tbr,
        "width": width,
        "height": height,
    }


def _select(formats: list[dict]) -> list[str]:
    selector_spec = getattr(downloader, "FORMAT_SELECTOR")
    ydl = YoutubeDL({"quiet": True, "no_warnings": True, "simulate": True})
    ydl._format_selection_exts = {"mp4"}
    info = {"id": "1", "title": "clip", "formats": formats}
    ydl.sort_formats(info)
    selector = ydl.build_format_selector(selector_spec)
    selected = selector(
        {
            "formats": info["formats"],
            "has_merged_format": True,
            "incomplete_formats": False,
            "has_audio_present": True,
            "is_webpage": False,
            "has_dual": False,
        }
    )
    return [str(item.get("format_id")) for item in selected]


def test_format_selector_prefers_muxed_h264_over_higher_bitrate_h265():
    # TikTok labels codecs as h264/h265, not avc1.
    selected = _select(
        [
            _fmt("h264", "h264", "aac", tbr=1200),
            _fmt("h265", "h265", "aac", tbr=2600),
        ]
    )
    assert selected == ["h264"]


def test_format_selector_merges_h264_video_with_audio_before_using_h265():
    selected = _select(
        [
            _fmt("h264-video", "h264", "none", tbr=1400),
            _fmt("audio", "none", "aac", tbr=128),
            _fmt("h265", "h265", "aac", tbr=2600),
        ]
    )
    assert any("h264-video" in item for item in selected)
    assert any("audio" in item for item in selected)
    assert all("h265" not in item for item in selected)


def test_format_selector_falls_back_to_mp4_when_only_h265_exists():
    selected = _select([_fmt("h265", "h265", "aac", tbr=2600)])
    assert selected == ["h265"]


def test_format_selector_prefers_best_h264_video_plus_m4a_over_low_res_muxed():
    selected = _select(
        [
            _fmt("muxed-360", "h264", "aac", tbr=600, width=360, height=640),
            _fmt("video-1080", "h264", "none", tbr=2500, width=1080, height=1920),
            _fmt("audio-aac", "none", "mp4a.40.2", ext="m4a", tbr=128),
        ]
    )
    assert any("video-1080" in item for item in selected)
    assert any("audio-aac" in item for item in selected)
    assert all("muxed-360" not in item for item in selected)


def test_format_selector_prefers_aac_audio_over_higher_bitrate_opus():
    selected = _select(
        [
            _fmt("video-1080", "h264", "none", tbr=2500),
            _fmt("audio-aac", "none", "mp4a.40.2", ext="m4a", tbr=128),
            _fmt("audio-opus", "none", "opus", ext="webm", tbr=160),
        ]
    )
    assert any("video-1080" in item for item in selected)
    assert any("audio-aac" in item for item in selected)
    assert all("audio-opus" not in item for item in selected)


def test_format_selector_prefers_progressive_mp4_with_unknown_codecs():
    # Instagram progressive formats (video_versions) have unknown codecs.
    selected = _select(
        [
            _fmt("progressive", None, None),
            _fmt("vp9-video", "vp09.00.31.08", "none", tbr=1974),
            _fmt("audio-aac", "none", "mp4a.40.5", ext="m4a", tbr=59),
        ]
    )
    assert selected == ["progressive"]


def test_format_selector_pairs_vp9_video_with_aac_audio_when_no_progressive_exists():
    selected = _select(
        [
            _fmt("vp9-video", "vp09.00.31.08", "none", tbr=1974),
            _fmt("audio-aac", "none", "mp4a.40.5", ext="m4a", tbr=59),
        ]
    )
    assert any("vp9-video" in item for item in selected)
    assert any("audio-aac" in item for item in selected)


def test_format_selector_rejects_video_only_formats():
    # Instagram serves this degraded list to IPv6 clients (yt-dlp #16327).
    selected = _select(
        [
            _fmt("progressive-no-audio", None, "none"),
            _fmt("vp9-video", "vp09.00.31.08", "none", tbr=1974),
        ]
    )
    assert selected == []


def test_format_selector_keeps_video_with_unknown_audio_codec():
    selected = _select([_fmt("combined", None, None)])
    assert selected == ["combined"]


def test_force_ipv4_sets_curl_ipresolve_for_impersonated_requests():
    from curl_cffi.const import CurlIpResolve, CurlOpt
    from curl_cffi.requests import Session

    downloader._force_ipv4()
    session = Session()
    assert session.curl_options.get(CurlOpt.IPRESOLVE) == CurlIpResolve.V4


def test_downloader_forces_ipv4(tmp_path: Path, monkeypatch):
    captured: dict = {}

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            captured.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            out_dir = Path(self.opts["outtmpl"]).parent
            (out_dir / "clip.mp4").write_bytes(b"video")
            return {"id": "clip", "title": "clip", "duration": 1}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})
    monkeypatch.setattr(downloader, "_instagram_public_video_fallback", lambda *_args, **_kwargs: None)

    downloader.download_media(
        "https://www.instagram.com/reel/DhhAmnph623/",
        tmp_path,
        1024 * 1024,
    )

    assert captured["source_address"] == "0.0.0.0"


def test_downloader_retries_instagram_without_impersonation(tmp_path: Path, monkeypatch):
    calls: list[bool] = []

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
            impersonating = self._impersonate_target_available(None)
            calls.append(impersonating)
            if impersonating:
                raise RuntimeError(
                    "ERROR: [Instagram] Dhg299IsC5y: Requested format is not available"
                )
            out_dir = Path(self.opts["outtmpl"]).parent
            (out_dir / "clip.mp4").write_bytes(b"video")
            return {"id": "clip", "title": "clip", "duration": 1}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(downloader, "probe_media", lambda _path: {})
    monkeypatch.setattr(downloader, "_instagram_public_video_fallback", lambda *_args, **_kwargs: None)

    result = downloader.download_media(
        "https://www.instagram.com/reel/Dhg299IsC5y/",
        tmp_path,
        1024 * 1024,
    )

    assert calls == [True, False]
    assert result.filename.endswith(".mp4")


def test_downloader_does_not_retry_format_error_for_other_platforms(tmp_path: Path, monkeypatch):
    calls: list[int] = []

    class FakeYDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, url, download=True):
            calls.append(1)
            raise RuntimeError("ERROR: Requested format is not available")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)

    with pytest.raises(downloader.DownloadError) as error:
        downloader.download_media("https://www.tiktok.com/@a/video/1", tmp_path, 1024)

    assert len(calls) == 1
    assert error.value.code == "NO_AUDIO_FORMAT"
    assert "audio" in error.value.message.lower()


def test_map_extract_error_maps_bot_check_to_platform_blocked():
    mapped = downloader._map_extract_error(
        RuntimeError("ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies")
    )
    assert mapped.code == "PLATFORM_BLOCKED"
    assert "bloqueo" in mapped.message.lower()


def test_map_extract_error_keeps_private_content_private():
    mapped = downloader._map_extract_error(RuntimeError("This video is private"))
    assert mapped.code == "PRIVATE_OR_UNAVAILABLE"


def test_map_extract_error_maps_missing_audio_format_clearly():
    mapped = downloader._map_extract_error(
        yt_dlp.utils.ExtractorError("Requested format is not available")
    )
    assert mapped.code == "NO_AUDIO_FORMAT"
    assert "audio" in mapped.message.lower()
