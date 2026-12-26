from app.image_fallback import extract_image_urls, extract_og_image


def test_extract_image_urls_keeps_signed_cdn_photos_and_skips_static_assets():
    html = """
    <meta property="og:image" content="https://scontent.cdninstagram.com/v/t51/photo_n.jpg?oh=abc&amp;oe=123" />
    <img src="https://static.cdninstagram.com/rsrc.php/logo.webp" />
    <img src="https://scontent.cdninstagram.com/v/t51/photo_n.jpg?oh=abc&amp;oe=123" />
    <img src="https://scontent.cdninstagram.com/v/t51/second_n.jpg?oh=def" />
    """
    urls = extract_image_urls(html)
    assert urls == [
        "https://scontent.cdninstagram.com/v/t51/photo_n.jpg?oh=abc&oe=123",
        "https://scontent.cdninstagram.com/v/t51/second_n.jpg?oh=def",
    ]


def test_extract_og_image_returns_only_the_post_preview():
    html = """
    <meta property="og:image" content="https://scontent.cdninstagram.com/v/t51/photo_n.jpg?oh=abc&amp;oe=123" />
    <img src="https://scontent.cdninstagram.com/v/t51/related_n.jpg?oh=zzz" />
    """
    assert extract_og_image(html) == [
        "https://scontent.cdninstagram.com/v/t51/photo_n.jpg?oh=abc&oe=123"
    ]


def test_extract_image_urls_reads_escaped_json_urls():
    html = r'{"url":"https:\/\/instagram.fna.fbcdn.net\/v\/t51\/pic_n.jpg?oh=1"}'
    urls = extract_image_urls(html)
    assert urls == ["https://instagram.fna.fbcdn.net/v/t51/pic_n.jpg?oh=1"]
