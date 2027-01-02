package com.altoque.app

import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.net.URLDecoder
import java.util.Locale

object LinkResolver {
    private val SHORT_HOSTS = setOf(
        "t.co",
        "bit.ly",
        "tinyurl.com",
        "l.instagram.com",
        "l.facebook.com",
        "lm.facebook.com",
        "fb.me",
        "goo.gl",
        "ow.ly",
        "is.gd",
        "cutt.ly",
        "shorturl.at",
        "lnkd.in",
        "buff.ly",
        "rebrand.ly",
    )
    private val WRAPPER_HOSTS = SHORT_HOSTS + setOf(
        "www.google.com",
        "google.com",
        "www.youtube.com",
        "youtube.com",
    )
    private val WRAPPER_KEYS = setOf("u", "url", "q", "to", "redirect", "next", "target")
    private val USER_AGENT =
        "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36"

    fun resolve(raw: String, maxHops: Int = 5): String {
        var current = raw.trim()
        var hops = 0
        while (hops < maxHops) {
            val unwrapped = unwrapQuery(current)
            if (unwrapped != null && unwrapped != current) {
                current = unwrapped
                hops++
                continue
            }
            val uri = runCatching { URI(current) }.getOrNull() ?: return current
            val host = uri.host?.lowercase(Locale.US)?.trimEnd('.') ?: return current
            if (!SHORT_HOSTS.contains(host)) return current
            val next = followRedirect(current) ?: return current
            if (next == current) return current
            current = next
            hops++
        }
        return current
    }

    private fun unwrapQuery(url: String): String? {
        val uri = runCatching { URI(url) }.getOrNull() ?: return null
        val host = uri.host?.lowercase(Locale.US)?.trimEnd('.') ?: return null
        if (!WRAPPER_HOSTS.contains(host)) return null
        val rawQuery = uri.rawQuery ?: return null
        for (part in rawQuery.split("&")) {
            val index = part.indexOf('=')
            if (index <= 0) continue
            val key = runCatching { URLDecoder.decode(part.substring(0, index), "UTF-8") }
                .getOrDefault(part.substring(0, index))
                .lowercase(Locale.US)
            if (!WRAPPER_KEYS.contains(key)) continue
            val value = runCatching { URLDecoder.decode(part.substring(index + 1), "UTF-8") }
                .getOrDefault(part.substring(index + 1))
                .trim()
            if (value.startsWith("https://", ignoreCase = true) || value.startsWith("http://", ignoreCase = true)) {
                return value
            }
        }
        return null
    }

    private fun followRedirect(url: String): String? {
        var connection: HttpURLConnection? = null
        return try {
            connection = (URL(url).openConnection() as HttpURLConnection).apply {
                instanceFollowRedirects = false
                requestMethod = "GET"
                connectTimeout = 8000
                readTimeout = 8000
                setRequestProperty("User-Agent", USER_AGENT)
                setRequestProperty("Accept", "*/*")
            }
            val code = connection.responseCode
            val location = connection.getHeaderField("Location")
            if (code in 300..399 && !location.isNullOrBlank()) {
                URL(URL(url), location).toString()
            } else {
                null
            }
        } catch (_: Exception) {
            null
        } finally {
            runCatching { connection?.disconnect() }
        }
    }
}
