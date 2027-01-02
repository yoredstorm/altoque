package com.altoque.app

import android.content.Context

object LinkIntake {
    private val URL_REGEX = Regex("""https?://[^\s<>"']+""", RegexOption.IGNORE_CASE)
    private val TRAILING_PUNCTUATION = Regex("""[.,);\]!?>"']+$""")
    private const val MAX_URLS = 5

    data class Result(val count: Int, val error: String?)

    fun accept(context: Context, text: String, origin: String): Result {
        val app = context.applicationContext
        val rawUrls = URL_REGEX.findAll(text)
            .map { it.value.replace(TRAILING_PUNCTUATION, "") }
            .filter { it.isNotEmpty() }
            .distinct()
            .toList()
        if (rawUrls.isEmpty()) {
            return Result(0, "No hay un enlace https en el texto.")
        }
        var count = 0
        var lastError: String? = null
        for (raw in rawUrls) {
            if (count >= MAX_URLS) break
            val direct = PublicationUrl.parse(raw)
            val parsed = if (direct.url != null) direct else PublicationUrl.parse(LinkResolver.resolve(raw))
            if (parsed.url == null) {
                lastError = parsed.error
                continue
            }
            val job = NativeDownloadManager.enqueue(app, parsed.url, "auto", origin)
            if (job == null) {
                lastError = "La cola está llena. Espera a que termine una descarga."
                break
            }
            count++
        }
        if (count == 0) {
            return Result(0, lastError ?: "No hay un enlace https en el texto.")
        }
        return Result(count, null)
    }
}
