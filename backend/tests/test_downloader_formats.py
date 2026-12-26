from __future__ import annotations

from yt_dlp import YoutubeDL

from app import downloader


def _fmt(format_id: str, vcodec: str, acodec: str = "aac", tbr: int = 1000, ext: str = "mp4") -> dict:
    return {
        "format_id": format_id,
        "url": f"https://example.invalid/{format_id}",
        "ext": ext,
        "vcodec": vcodec,
        "acodec": acodec,
        "tbr": tbr,
        "width": 1080,
        "height": 1920,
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
