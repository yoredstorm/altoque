from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from app import media


def _probe(
    vcodec: str = "hevc",
    acodec: str | None = "aac",
    width: int = 1080,
    height: int = 1920,
    duration: float = 10.0,
) -> dict:
    streams = [
        {"codec_type": "video", "codec_name": vcodec, "width": width, "height": height},
    ]
    if acodec is not None:
        streams.append({"codec_type": "audio", "codec_name": acodec})
    return {
        "streams": streams,
        "format": {
            "duration": str(duration),
            "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
        },
    }


def _cmd(probe: dict, tmp_path: Path, max_dimension: int = 1920) -> list[str]:
    source = tmp_path / "in.mp4"
    target = tmp_path / "out.mp4"
    source.write_bytes(b"x")
    return media.build_transcode_command(source, target, probe, max_dimension=max_dimension)


def _value_after(args: list[str], flag: str) -> str:
    return args[args.index(flag) + 1]


def test_needs_transcode_false_for_h264_aac_mp4(tmp_path: Path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"x")
    assert media.needs_transcode(path, _probe("h264", "aac")) is False


def test_needs_transcode_true_for_hevc_mp4(tmp_path: Path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"x")
    assert media.needs_transcode(path, _probe("hevc", "aac")) is True


def test_transcode_command_limits_input_and_output_threads(tmp_path: Path):
    cmd = _cmd(_probe("hevc", "aac"), tmp_path)
    assert cmd[0] == "ffmpeg"
    input_index = cmd.index("-i")
    decoder_threads = cmd.index("-threads")
    assert decoder_threads < input_index
    assert cmd[decoder_threads + 1] == "1"
    assert _value_after(cmd, "-threads:v") == "1"
    assert _value_after(cmd, "-filter_threads") == "1"


def test_transcode_command_uses_low_memory_x264_settings(tmp_path: Path):
    cmd = _cmd(_probe("hevc", "aac"), tmp_path)
    assert _value_after(cmd, "-tune") == "zerolatency"
    x264 = _value_after(cmd, "-x264-params")
    for setting in ("ref=1", "bframes=0", "rc-lookahead=0", "sync-lookahead=0"):
        assert setting in x264
    assert _value_after(cmd, "-pix_fmt") == "yuv420p"
    assert _value_after(cmd, "-movflags") == "+faststart"
    assert "-progress" in cmd


def test_transcode_command_copies_aac_audio_and_encodes_other_codecs(tmp_path: Path):
    copy_cmd = _cmd(_probe("hevc", "aac"), tmp_path)
    assert _value_after(copy_cmd, "-c:a") == "copy"
    encode_cmd = _cmd(_probe("hevc", "opus"), tmp_path)
    assert _value_after(encode_cmd, "-c:a") == "aac"


def test_transcode_command_keeps_1080p_vertical_without_scaling(tmp_path: Path):
    cmd = _cmd(_probe("hevc", "aac", width=1080, height=1920), tmp_path)
    assert "-vf" not in cmd


def test_transcode_command_downscales_only_above_1080p_long_side(tmp_path: Path):
    landscape = _cmd(_probe("hevc", "aac", width=3840, height=2160), tmp_path)
    assert _value_after(landscape, "-vf") == "scale=1920:-2"
    portrait = _cmd(_probe("hevc", "aac", width=2160, height=3840), tmp_path)
    assert _value_after(portrait, "-vf") == "scale=-2:1920"


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="needs ffmpeg and ffprobe",
)
def test_transcode_to_mp4_produces_compatible_mp4(tmp_path: Path):
    source = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=24:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(source),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    probe = media.probe_media(source)
    progress: list[int] = []
    result = media.transcode_to_mp4(
        source,
        tmp_path,
        probe=probe,
        timeout=30,
        on_progress=progress.append,
    )
    assert result == tmp_path / "clip-compat.mp4"
    assert result.exists() and result.stat().st_size > 0
    output_probe = media.probe_media(result)
    assert output_probe
    assert "mp4" in str((output_probe.get("format") or {}).get("format_name") or "")
    video = next(
        stream for stream in output_probe["streams"] if stream.get("codec_type") == "video"
    )
    assert video.get("codec_name") == "h264"
