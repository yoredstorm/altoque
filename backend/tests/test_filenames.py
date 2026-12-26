from datetime import datetime

from app.filenames import safe_download_name, stamp_download_name


def test_safe_download_name_strips_path_and_reserved_chars():
    assert safe_download_name('reel:../malo?.mp4') == "reel_malo.mp4"


def test_safe_download_name_falls_back_when_empty():
    assert safe_download_name("???") == "al-toque-media"


def test_stamp_download_name_keeps_index_and_adds_local_time():
    now = datetime(2026, 12, 26, 11, 43, 52)
    assert stamp_download_name("al-toque-01.jpg", now=now) == "al-toque-20261226-114352-01.jpg"
    assert stamp_download_name("Titulo.mp4", now=now) == "Titulo-20261226-114352.mp4"
    assert stamp_download_name("Carrusel-01.jpg", now=now) == "Carrusel-20261226-114352-01.jpg"
