package com.altoque.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class InstagramPublicMediaTest {
    @Test
    fun extractsFullSizePhotosFromACarouselAndKeepsMixedVideos() {
        val items = InstagramPublicMedia.extractItems(MIXED_CAROUSEL_PAGE, POST_URL)
        assertEquals(2, items.size)
        assertEquals(InstagramPublicMedia.Kind.IMAGE, items[0].kind)
        assertTrue(items[0].url.contains("full-one.jpg"))
        assertTrue(!items[0].url.contains("s150x150"))
        assertEquals(InstagramPublicMedia.Kind.VIDEO, items[1].kind)
        assertTrue(items[1].url.contains("clip.mp4"))
    }

    @Test
    fun usesPageUserAgentsThatReceivePublicMediaJson() {
        val agents = InstagramPublicMedia.pageUserAgents()
        assertEquals("Mozilla/5.0", agents.first())
        assertTrue(agents.none { it.contains("Android 14") })
        assertTrue(agents.any { it.contains("Googlebot") })
    }

    @Test
    fun prefersTheUnscaledCandidateWhenInstagramOmitsWidthAndHeight() {
        val items = InstagramPublicMedia.extractItems(PHOTO_PAGE, POST_URL)
        assertEquals(1, items.size)
        assertEquals("https://instagram.xx.fbcdn.net/v/full-one.jpg?stp=dst-jpg_e35_tt6", items[0].url)
    }

    companion object {
        private const val POST_URL = "https://www.instagram.com/p/Dhp8TFEDhFd/"
        private const val PHOTO_PAGE = """
            <html><script type="application/json">
            {"code":"Dhp8TFEDhFd","media_type":1,"original_width":1080,"original_height":1350,
             "image_versions2":{"candidates":[
               {"url":"https://instagram.xx.fbcdn.net/v/full-one.jpg?stp=dst-jpg_e35_tt6"},
               {"url":"https://instagram.xx.fbcdn.net/v/full-one.jpg?stp=dst-jpg_e35_p720x720_tt6"},
               {"url":"https://instagram.xx.fbcdn.net/v/full-one.jpg?stp=c0.135.1080.1080a_dst-jpg_e35_s150x150_tt6"}
             ]}}
            </script></html>
        """
        private const val MIXED_CAROUSEL_PAGE = """
            <html><script type="application/json">
            {"code":"Dhp8TFEDhFd","carousel_media":[
              {"media_type":1,"image_versions2":{"candidates":[
                {"url":"https://instagram.xx.fbcdn.net/v/full-one.jpg?stp=dst-jpg_e35_tt6"},
                {"url":"https://instagram.xx.fbcdn.net/v/full-one.jpg?stp=c0.135.1080.1080a_dst-jpg_e35_s150x150_tt6"}
              ]}},
              {"media_type":2,"has_audio":true,
               "video_versions":[{"type":101,"url":"https://instagram.xx.fbcdn.net/v/clip.mp4"}],
               "image_versions2":{"candidates":[
                 {"url":"https://instagram.xx.fbcdn.net/v/poster.jpg?stp=dst-jpg_e35_tt6"}
               ]}}
            ]}
            </script></html>
        """
    }
}
