from __future__ import annotations

from yt_dlp import YoutubeDL

from app import downloader


def _fmt(
    format_id: str,
    vcodec: str,
    acodec: str = "aac",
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


def test_map_extract_error_maps_bot_check_to_platform_blocked():
    mapped = downloader._map_extract_error(
        RuntimeError("ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies")
    )
    assert mapped.code == "PLATFORM_BLOCKED"
    assert "bloqueo" in mapped.message.lower()


def test_map_extract_error_keeps_private_content_private():
    mapped = downloader._map_extract_error(RuntimeError("This video is private"))
    assert mapped.code == "PRIVATE_OR_UNAVAILABLE"
