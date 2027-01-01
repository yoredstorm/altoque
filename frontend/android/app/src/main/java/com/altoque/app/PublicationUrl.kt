package com.altoque.app

import java.net.URI
import java.util.Locale

object PublicationUrl {
    private val ALLOWED_DOMAINS = listOf(
        "tiktok.com",
        "instagram.com",
        "facebook.com",
        "fb.watch",
        "x.com",
        "twitter.com",
        "threads.net",
        "threads.com",
        "pinterest.com",
        "pin.it",
        "reddit.com",
        "redd.it",
        "vimeo.com",
        "bsky.app",
        "youtube.com",
        "youtube-nocookie.com",
        "youtu.be",
    )

    fun errorFor(raw: String): String? {
        val text = raw.trim()
        if (text.isEmpty()) {
            return "Pega un enlace válido."
        }
        val uri = try {
            URI(text)
        } catch (_: Exception) {
            return "Pega un enlace válido."
        }
        if (!uri.scheme.equals("https", ignoreCase = true)) {
            return "Solo se aceptan enlaces https."
        }
        if (!uri.userInfo.isNullOrEmpty()) {
            return "El enlace no es válido."
        }
        val host = uri.host?.lowercase(Locale.US)?.trimEnd('.') ?: return "El enlace no es válido."
        if (uri.port != -1 && uri.port != 443) {
            return "El enlace no es válido."
        }
        if (!isAllowedHost(host)) {
            return "Esa red no está soportada."
        }
        return null
    }

    fun isAllowedHost(host: String): Boolean =
        ALLOWED_DOMAINS.any { host == it || host.endsWith(".$it") }
}
