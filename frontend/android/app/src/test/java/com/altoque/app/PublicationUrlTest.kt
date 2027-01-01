package com.altoque.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PublicationUrlTest {
    @Test
    fun acceptsSupportedHttpsPosts() {
        assertNull(PublicationUrl.errorFor("https://www.instagram.com/reel/AbCdEf123/"))
        assertNull(PublicationUrl.errorFor("https://vm.tiktok.com/ZMabcdef/"))
        assertNull(PublicationUrl.errorFor("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))
        assertNull(PublicationUrl.errorFor("https://youtu.be/dQw4w9WgXcQ"))
    }

    @Test
    fun rejectsUnsupportedSchemesHostsAndCredentials() {
        assertEquals("Solo se aceptan enlaces https.", PublicationUrl.errorFor("http://instagram.com/reel/abc/"))
        assertEquals("Esa red no está soportada.", PublicationUrl.errorFor("https://example.com/video/1"))
        assertEquals("El enlace no es válido.", PublicationUrl.errorFor("https://user:pass@instagram.com/reel/abc/"))
        assertEquals("El enlace no es válido.", PublicationUrl.errorFor("https://instagram.com:8443/reel/abc/"))
        assertEquals("Pega un enlace válido.", PublicationUrl.errorFor("no es un enlace"))
    }
}
