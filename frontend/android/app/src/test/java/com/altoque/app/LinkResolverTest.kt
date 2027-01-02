package com.altoque.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class LinkResolverTest {
    @Test
    fun unwrapsQueryWrappersWithoutNetwork() {
        assertEquals(
            "https://www.instagram.com/reel/AbCdEf123/",
            LinkResolver.resolve(
                "https://l.instagram.com/?u=https%3A%2F%2Fwww.instagram.com%2Freel%2FAbCdEf123%2F&e=abc",
            ),
        )
        assertEquals(
            "https://www.facebook.com/reel/123456/",
            LinkResolver.resolve("https://l.facebook.com/l.php?u=https%3A%2F%2Fwww.facebook.com%2Freel%2F123456%2F"),
        )
    }

    @Test
    fun normalizesSupportedPublicationsAndStripsTracking() {
        val parsed = PublicationUrl.parse(
            "https://www.instagram.com/reel/AbCdEf123/?igsh=abc&utm_source=share",
        )
        assertNull(parsed.error)
        assertEquals("https://www.instagram.com/reel/AbCdEf123", parsed.url)

        val youtube = PublicationUrl.parse("https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=abc")
        assertNull(youtube.error)
        assertEquals("https://www.youtube.com/watch?v=dQw4w9WgXcQ", youtube.url)

        assertEquals(
            "Pega el enlace de una publicación concreta.",
            PublicationUrl.errorFor("https://www.youtube.com/watch/"),
        )
    }
}
