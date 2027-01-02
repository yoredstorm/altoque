package com.altoque.app

import java.net.URI
import java.net.URLDecoder
import java.net.URLEncoder
import java.util.Locale

object PublicationUrl {
    data class Parsed(val url: String?, val error: String?)

    private data class Adapter(val suffixes: List<String>, val patterns: List<Regex>)

    private val TRACKING_PARAMS = setOf(
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "fbclid",
        "gclid",
        "igsh",
        "igshid",
        "si",
        "feature",
        "pp",
        "ref",
        "ref_src",
        "ref_url",
        "s",
        "t",
        "mibextid",
    )

    private val ADAPTERS = listOf(
        Adapter(
            listOf("tiktok.com"),
            listOf(
                Regex("""/video/\d+""", RegexOption.IGNORE_CASE),
                Regex("""/photo/\d+""", RegexOption.IGNORE_CASE),
                Regex("""^/t/[\w-]+""", RegexOption.IGNORE_CASE),
                Regex("""^/[\w-]+/?$""", RegexOption.IGNORE_CASE),
            ),
        ),
        Adapter(
            listOf("instagram.com"),
            listOf(Regex("""/(p|reel|tv)/[\w-]+""", RegexOption.IGNORE_CASE)),
        ),
        Adapter(
            listOf("facebook.com", "fb.watch"),
            listOf(
                Regex("""/reel/\d+""", RegexOption.IGNORE_CASE),
                Regex("""/videos/\d+""", RegexOption.IGNORE_CASE),
                Regex("""/watch""", RegexOption.IGNORE_CASE),
                Regex("""/share/""", RegexOption.IGNORE_CASE),
                Regex("""^/[\w.-]+/?$""", RegexOption.IGNORE_CASE),
            ),
        ),
        Adapter(
            listOf("x.com", "twitter.com"),
            listOf(Regex("""/status/\d+""", RegexOption.IGNORE_CASE)),
        ),
        Adapter(
            listOf("threads.net", "threads.com"),
            listOf(
                Regex("""/post/[\w-]+""", RegexOption.IGNORE_CASE),
                Regex("""/t/[\w-]+""", RegexOption.IGNORE_CASE),
            ),
        ),
        Adapter(
            listOf("pinterest.com", "pin.it"),
            listOf(
                Regex("""/pin/[\w-]+""", RegexOption.IGNORE_CASE),
                Regex("""^/[\w-]+/?$""", RegexOption.IGNORE_CASE),
            ),
        ),
        Adapter(
            listOf("reddit.com", "redd.it"),
            listOf(
                Regex("""/comments/[\w]+""", RegexOption.IGNORE_CASE),
                Regex("""^/[\w]+/?$""", RegexOption.IGNORE_CASE),
            ),
        ),
        Adapter(listOf("vimeo.com"), listOf(Regex("""/\d+""", RegexOption.IGNORE_CASE))),
        Adapter(
            listOf("bsky.app"),
            listOf(Regex("""/profile/[^/]+/post/[\w]+""", RegexOption.IGNORE_CASE)),
        ),
        Adapter(
            listOf("youtube.com", "youtube-nocookie.com"),
            listOf(
                Regex("""^/watch/?$""", RegexOption.IGNORE_CASE),
                Regex("""^/shorts/[\w-]{6,}/?$""", RegexOption.IGNORE_CASE),
            ),
        ),
        Adapter(
            listOf("youtu.be"),
            listOf(Regex("""^/[\w-]{6,}/?$""", RegexOption.IGNORE_CASE)),
        ),
    )

    private fun isYoutubeHost(host: String): Boolean =
        host == "youtu.be" ||
            host.endsWith(".youtu.be") ||
            host == "youtube.com" ||
            host.endsWith(".youtube.com") ||
            host == "youtube-nocookie.com" ||
            host.endsWith(".youtube-nocookie.com")

    fun parse(raw: String): Parsed {
        val text = raw.trim()
        if (text.isEmpty()) return Parsed(null, "Pega un enlace válido.")
        val uri = try {
            URI(text)
        } catch (_: Exception) {
            return Parsed(null, "Pega un enlace válido.")
        }
        val scheme = uri.scheme ?: return Parsed(null, "Pega un enlace válido.")
        if (!scheme.equals("https", ignoreCase = true)) {
            return Parsed(null, "Solo se aceptan enlaces https.")
        }
        if (!uri.userInfo.isNullOrEmpty()) {
            return Parsed(null, "El enlace no es válido.")
        }
        val host = uri.host?.lowercase(Locale.US)?.trimEnd('.') ?: return Parsed(null, "El enlace no es válido.")
        if (host.isEmpty()) return Parsed(null, "El enlace no es válido.")
        if (uri.port != -1 && uri.port != 443) {
            return Parsed(null, "El enlace no es válido.")
        }
        val adapter = ADAPTERS.firstOrNull { candidate ->
            candidate.suffixes.any { suffix -> host == suffix || host.endsWith(".$suffix") }
        } ?: return Parsed(null, "Esa red no está soportada.")
        val path = uri.path.orEmpty()
        if (adapter.patterns.none { pattern -> pattern.containsMatchIn(path) }) {
            return Parsed(null, "Pega el enlace de una publicación concreta.")
        }
        val isYoutube = isYoutubeHost(host)
        val pairs = parseQuery(uri.rawQuery.orEmpty())
        if (isYoutube && (path.equals("/watch", ignoreCase = true) || path.equals("/watch/", ignoreCase = true))) {
            val videoId = pairs.firstOrNull { it.first == "v" }?.second
            if (videoId.isNullOrEmpty()) {
                return Parsed(null, "Pega el enlace de una publicación concreta.")
            }
        }
        val filtered = pairs.filter { (key, _) ->
            val name = key.lowercase(Locale.US)
            if (TRACKING_PARAMS.contains(name)) {
                false
            } else if (isYoutube) {
                name == "v"
            } else {
                true
            }
        }
        val normalizedPath = when {
            path.isEmpty() -> "/"
            path != "/" && path.endsWith("/") -> path.dropLast(1)
            else -> path
        }
        val search = filtered.joinToString("&") { (key, value) ->
            "${encode(key)}=${encode(value)}"
        }
        return Parsed("https://$host$normalizedPath${if (search.isNotEmpty()) "?$search" else ""}", null)
    }

    fun errorFor(raw: String): String? = parse(raw).error

    private fun parseQuery(rawQuery: String): List<Pair<String, String>> {
        if (rawQuery.isEmpty()) return emptyList()
        return rawQuery.split("&").filter { it.isNotEmpty() }.map { part ->
            val index = part.indexOf('=')
            val key = if (index >= 0) part.substring(0, index) else part
            val value = if (index >= 0) part.substring(index + 1) else ""
            decode(key) to decode(value)
        }
    }

    private fun decode(value: String): String =
        runCatching { URLDecoder.decode(value, "UTF-8") }.getOrDefault(value)

    private fun encode(value: String): String =
        runCatching { URLEncoder.encode(value, "UTF-8") }.getOrDefault(value)
}
