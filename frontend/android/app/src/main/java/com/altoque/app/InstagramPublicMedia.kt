package com.altoque.app

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URI
import java.util.Locale

object InstagramPublicMedia {
    enum class Kind { IMAGE, VIDEO }

    data class Item(
        val kind: Kind,
        val url: String,
        val hasAudio: Boolean = true,
    )

    private const val PAGE_LIMIT = 2 * 1024 * 1024
    private const val MEDIA_UA = "Mozilla/5.0"
    private val PAGE_UAS = listOf(
        "Mozilla/5.0",
        "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    )
    private const val MAX_ITEMS = 20
    private val SHORTCODE = Regex("""/(?:p|reel|tv)/([\w-]+)""", RegexOption.IGNORE_CASE)
    private val SCRIPT = Regex("""<script[^>]*>(.*?)</script>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
    private val SIZE_TOKEN = Regex("""(?:^|_)[sp](\d+)x(\d+)(?:_|$)""", RegexOption.IGNORE_CASE)
    private val PAGE_HOSTS = listOf("instagram.com")
    private val MEDIA_HOSTS = listOf("cdninstagram.com", "fbcdn.net")

    fun isPhotoPost(url: String): Boolean {
        val path = runCatching { URI(url).path.orEmpty() }.getOrDefault("")
        return path.contains("/p/", ignoreCase = true)
    }

    fun pageUserAgents(): List<String> = PAGE_UAS

    fun extractItems(page: String, url: String): List<Item> {
        val code = shortcode(url) ?: return emptyList()
        val node = findMediaNode(page, code) ?: return emptyList()
        val carousel = node.optJSONArray("carousel_media")
        val items = mutableListOf<Item>()
        if (carousel != null && carousel.length() > 0) {
            for (index in 0 until carousel.length()) {
                val child = carousel.optJSONObject(index) ?: continue
                itemFromMedia(child)?.let(items::add)
                if (items.size >= MAX_ITEMS) break
            }
        } else {
            itemFromMedia(node)?.let(items::add)
        }
        return items
    }

    fun download(
        url: String,
        workDir: File,
        cancelled: () -> Boolean,
        onProgress: (done: Int, total: Int) -> Unit,
    ): List<File> {
        if (cancelled()) {
            throw IllegalStateException("Descarga cancelada.")
        }
        val items = loadItems(url)
        if (items.isEmpty()) {
            return emptyList()
        }
        val saved = mutableListOf<File>()
        items.forEachIndexed { index, item ->
            if (cancelled()) {
                throw IllegalStateException("Descarga cancelada.")
            }
            onProgress(index, items.size)
            val target = File(workDir, "%02d.%s".format(Locale.US, index + 1, extensionOf(item)))
            downloadToFile(item.url, target, allowPage = false)
            if (target.isFile && target.length() > 0L) {
                saved.add(target)
            }
        }
        onProgress(items.size, items.size)
        return saved
    }

    private fun findMediaNode(page: String, code: String): JSONObject? {
        val hits = mutableListOf<JSONObject>()
        val normalized = page.replace("\\/", "/").replace("&amp;", "&")
        SCRIPT.findAll(normalized).forEach { match ->
            val block = match.groupValues[1]
            if (!block.contains(code)) return@forEach
            parseJson(block)?.let { walk(it, code, hits) }
        }
        return hits.firstOrNull { it.optJSONArray("carousel_media")?.length() ?: 0 > 0 }
            ?: hits.firstOrNull { it.has("video_versions") || it.has("image_versions2") }
            ?: hits.firstOrNull()
    }

    private fun parseJson(block: String): Any? {
        val text = block.trim()
        if (text.isEmpty()) return null
        return try {
            when (text.first()) {
                '{' -> JSONObject(text)
                '[' -> JSONArray(text)
                else -> null
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun walk(value: Any?, code: String, hits: MutableList<JSONObject>) {
        when (value) {
            is JSONObject -> {
                val nodeCode = value.optString("code").ifEmpty { value.optString("shortcode") }
                if (nodeCode == code &&
                    (value.has("carousel_media") || value.has("image_versions2") || value.has("video_versions"))
                ) {
                    hits.add(value)
                }
                val keys = value.keys()
                while (keys.hasNext()) {
                    walk(value.opt(keys.next()), code, hits)
                }
            }
            is JSONArray -> {
                for (index in 0 until value.length()) {
                    walk(value.opt(index), code, hits)
                }
            }
        }
    }

    private fun itemFromMedia(media: JSONObject): Item? {
        val videos = media.optJSONArray("video_versions")
        if (videos != null && videos.length() > 0) {
            val best = bestVersion(videos) ?: return null
            val hasAudio = if (media.has("has_audio")) media.optBoolean("has_audio", true) else true
            return Item(Kind.VIDEO, best, hasAudio)
        }
        val image = bestImage(media) ?: return null
        return Item(Kind.IMAGE, image)
    }

    private fun bestImage(media: JSONObject): String? {
        val candidates = media.optJSONObject("image_versions2")?.optJSONArray("candidates")
        val fromCandidates = candidates?.let { bestVersion(it) }
        if (!fromCandidates.isNullOrEmpty()) {
            return fromCandidates
        }
        val display = media.optString("display_uri").ifEmpty { media.optString("display_url") }
        return display.takeIf { it.startsWith("https://") }
    }

    private fun bestVersion(versions: JSONArray): String? {
        var bestUrl: String? = null
        var bestScore = -1
        for (index in 0 until versions.length()) {
            val candidate = versions.optJSONObject(index) ?: continue
            val mediaUrl = candidate.optString("url")
            if (!mediaUrl.startsWith("https://") || !allowedHost(mediaUrl, MEDIA_HOSTS)) {
                continue
            }
            val score = qualityScore(candidate, mediaUrl)
            if (score > bestScore) {
                bestScore = score
                bestUrl = mediaUrl
            }
        }
        return bestUrl
    }

    private fun qualityScore(candidate: JSONObject, mediaUrl: String): Int {
        val width = candidate.optInt("width")
        val height = candidate.optInt("height")
        if (width > 0 && height > 0) {
            return width * height
        }
        val size = SIZE_TOKEN.find(mediaUrl)
        if (size != null) {
            val w = size.groupValues[1].toInt()
            val h = size.groupValues[2].toInt()
            return w * h
        }
        return 10_000_000
    }

    private fun loadItems(url: String): List<Item> {
        var lastError: Exception? = null
        for (ua in PAGE_UAS) {
            try {
                val page = fetchText(url, allowPage = true, userAgent = ua)
                val items = extractItems(page, url)
                if (items.isNotEmpty()) {
                    return items
                }
            } catch (exc: Exception) {
                lastError = exc
            }
        }
        if (lastError != null) {
            throw lastError
        }
        return emptyList()
    }

    private fun fetchText(url: String, allowPage: Boolean, userAgent: String): String {
        val connection = open(url, allowPage, userAgent)
        try {
            val bytes = connection.inputStream.use { input ->
                input.readBytesLimited(PAGE_LIMIT)
            }
            return bytes.toString(Charsets.UTF_8)
        } finally {
            connection.disconnect()
        }
    }

    private fun downloadToFile(url: String, target: File, allowPage: Boolean) {
        val connection = open(url, allowPage, MEDIA_UA)
        try {
            val type = (connection.contentType ?: "").lowercase(Locale.US)
            if (type.isNotEmpty() &&
                !type.startsWith("image/") &&
                !type.startsWith("video/") &&
                "octet-stream" !in type
            ) {
                throw IllegalStateException("unexpected media type")
            }
            connection.inputStream.use { input ->
                target.outputStream().use { output -> input.copyTo(output) }
            }
        } finally {
            connection.disconnect()
        }
    }

    private fun open(url: String, allowPage: Boolean, userAgent: String): HttpURLConnection {
        var current = url
        repeat(5) {
            assertTarget(current, allowPage)
            val connection = (URI(current).toURL().openConnection() as HttpURLConnection).apply {
                instanceFollowRedirects = false
                connectTimeout = 20_000
                readTimeout = 20_000
                setRequestProperty("User-Agent", userAgent)
                setRequestProperty("Accept", if (allowPage) "text/html" else "*/*")
                if (!allowPage) {
                    setRequestProperty("Referer", "https://www.instagram.com/")
                }
            }
            val status = connection.responseCode
            if (status in 300..399) {
                val next = connection.getHeaderField("Location")
                connection.disconnect()
                if (next.isNullOrBlank()) {
                    throw IllegalStateException("redirect without location")
                }
                current = URI(current).resolve(next).toString()
                return@repeat
            }
            if (status !in 200..299) {
                connection.disconnect()
                throw IllegalStateException("http $status")
            }
            return connection
        }
        throw IllegalStateException("too many redirects")
    }

    private fun assertTarget(url: String, allowPage: Boolean) {
        val parsed = URI(url)
        if (!parsed.scheme.equals("https", ignoreCase = true)) {
            throw IllegalStateException("blocked media host")
        }
        val host = parsed.host?.lowercase(Locale.US).orEmpty()
        val allowed = if (allowPage) PAGE_HOSTS + MEDIA_HOSTS else MEDIA_HOSTS
        if (!allowedHost(url, allowed) || host.isEmpty()) {
            throw IllegalStateException("blocked media host")
        }
    }

    private fun allowedHost(url: String, suffixes: List<String>): Boolean {
        val host = runCatching { URI(url).host?.lowercase(Locale.US).orEmpty() }.getOrDefault("")
        return suffixes.any { host == it || host.endsWith(".$it") }
    }

    private fun extensionOf(item: Item): String {
        val path = runCatching { URI(item.url).path.orEmpty() }.getOrDefault("").lowercase(Locale.US)
        val ext = path.substringAfterLast('.', "")
        if (ext in setOf("jpg", "jpeg", "png", "webp", "gif", "mp4", "webm", "mov")) {
            return if (ext == "jpeg") "jpg" else ext
        }
        return if (item.kind == Kind.VIDEO) "mp4" else "jpg"
    }

    private fun shortcode(url: String): String? = SHORTCODE.find(url)?.groupValues?.get(1)

    private fun java.io.InputStream.readBytesLimited(limit: Int): ByteArray {
        val buffer = ByteArray(16 * 1024)
        val out = java.io.ByteArrayOutputStream()
        var total = 0
        while (true) {
            val read = read(buffer)
            if (read < 0) break
            total += read
            if (total > limit) {
                throw IllegalStateException("page too large")
            }
            out.write(buffer, 0, read)
        }
        return out.toByteArray()
    }
}
