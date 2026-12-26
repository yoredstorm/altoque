import pytest

from app.url_guard import UrlGuardError, extract_and_validate_url


def test_accepts_public_https_tiktok_url():
    url = "https://www.tiktok.com/@scout/video/7212345678901234567"
    assert extract_and_validate_url(url) == url


def test_extracts_first_https_url_from_share_text():
    text = "Mira este reel https://vm.tiktok.com/ZMabcdef/ ahora"
    assert extract_and_validate_url(text) == "https://vm.tiktok.com/ZMabcdef"


def test_strips_trailing_punctuation_from_extracted_url():
    text = "Link: https://www.instagram.com/reel/AbCdEf123/."
    assert extract_and_validate_url(text) == "https://www.instagram.com/reel/AbCdEf123"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.instagram.com/p/AbCdEf123/",
        "https://www.facebook.com/reel/123456789",
        "https://fb.watch/abc123/",
        "https://x.com/user/status/1234567890",
        "https://twitter.com/user/status/1234567890",
        "https://www.threads.net/@user/post/AbCdEf",
        "https://www.threads.com/@user/post/AbCdEf",
        "https://www.pinterest.com/pin/123456789/",
        "https://www.reddit.com/r/pics/comments/abc123/title/",
        "https://vimeo.com/123456789",
        "https://bsky.app/profile/user.bsky.social/post/abc123",
    ],
)
def test_accepts_supported_platform_hosts(url: str):
    normalized = extract_and_validate_url(url)
    assert normalized.startswith("https://")
    assert normalized.rstrip("/") == url.rstrip("/")


def test_rejects_http_urls():
    with pytest.raises(UrlGuardError) as exc:
        extract_and_validate_url("http://www.tiktok.com/@scout/video/1")
    assert exc.value.code == "INVALID_URL"


def test_rejects_unsupported_host():
    with pytest.raises(UrlGuardError) as exc:
        extract_and_validate_url("https://example.com/video.mp4")
    assert exc.value.code == "UNSUPPORTED_HOST"


def test_rejects_ip_hosts():
    with pytest.raises(UrlGuardError) as exc:
        extract_and_validate_url("https://127.0.0.1/secret")
    assert exc.value.code == "UNSUPPORTED_HOST"


def test_rejects_urls_with_credentials():
    with pytest.raises(UrlGuardError) as exc:
        extract_and_validate_url("https://user:pass@www.tiktok.com/@scout/video/1")
    assert exc.value.code == "INVALID_URL"


def test_rejects_empty_clipboard_text():
    with pytest.raises(UrlGuardError) as exc:
        extract_and_validate_url("   ")
    assert exc.value.code == "INVALID_URL"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/shorts/abcdefghijk",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtu.be/abcdefghijk",
        "https://m.youtube.com/shorts/abcdefghijk",
        "https://www.youtube-nocookie.com/shorts/abcdefghijk",
    ],
)
def test_rejects_youtube_urls_temporarily_with_clear_message(url: str):
    with pytest.raises(UrlGuardError) as exc:
        extract_and_validate_url(url)
    assert exc.value.code == "UNSUPPORTED_HOST"
    assert "YouTube" in exc.value.message
    assert "disponible" in exc.value.message


def test_hosts_that_only_resemble_youtube_are_rejected_generically():
    with pytest.raises(UrlGuardError) as exc:
        extract_and_validate_url("https://notyoutube.com/shorts/abcdefghijk")
    assert exc.value.code == "UNSUPPORTED_HOST"
    assert "YouTube" not in exc.value.message


def test_extracts_multiple_supported_urls():
    from app.url_guard import extract_and_validate_urls

    text = "uno https://vm.tiktok.com/ZMabcdef/ dos https://www.instagram.com/reel/AbCdEf123/"
    assert extract_and_validate_urls(text) == [
        "https://vm.tiktok.com/ZMabcdef",
        "https://www.instagram.com/reel/AbCdEf123",
    ]


def test_rejects_text_without_url():
    with pytest.raises(UrlGuardError) as exc:
        extract_and_validate_url("solo texto sin enlace")
    assert exc.value.code == "INVALID_URL"
