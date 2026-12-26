from app.filenames import safe_download_name


def test_safe_download_name_strips_path_and_reserved_chars():
    assert safe_download_name('reel:../malo?.mp4') == "reel_malo.mp4"


def test_safe_download_name_falls_back_when_empty():
    assert safe_download_name("???") == "al-toque-media"
