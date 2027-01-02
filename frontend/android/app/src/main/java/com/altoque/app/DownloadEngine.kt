package com.altoque.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Environment
import android.os.StatFs
import android.util.Base64
import androidx.exifinterface.media.ExifInterface
import com.farimarwat.commons.YoutubeDLRequest
import com.farimarwat.commons.YoutubeDLResponse
import com.farimarwat.library.YoutubeDL
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

class DownloadEngine(
    private val context: Context,
    private val workDir: File,
    private val callbacks: Callbacks,
) {
    interface Callbacks {
        fun onProgress(message: String, percent: Int?)
    }

    data class EngineFile(
        val path: String,
        val filename: String,
        val mimeType: String,
        val size: Long,
        val poster: String?,
        val uri: Uri?,
        val duplicate: Boolean,
    )

    data class EngineResult(
        val files: List<EngineFile>,
        val message: String,
        val uris: List<Uri>,
        val relayFiles: List<RelayServer.RelayFile>,
        val ephemeral: Boolean,
    )

    class Failure(val userMessage: String, val cancelled: Boolean = false) : Exception(userMessage)

    private val processId = AtomicReference<String?>(null)
    private val cancelled = AtomicBoolean(false)
    private var ffmpegChecked = false
    private var ffmpegPath: File? = null

    fun cancel() {
        cancelled.set(true)
        callbacks.onProgress("Cancelando…", null)
        processId.getAndSet(null)?.let { id ->
            runCatching { YoutubeDL.getInstance().destroyProcessById(id) }
        }
    }

    fun run(url: String, mode: String): EngineResult {
        val ephemeral = mode == "ephemeral"
        val effectiveMode = if (ephemeral) "auto" else mode
        try {
            if (cancelled.get()) throw Failure("Descarga cancelada.", true)
            ensureFreeSpace()
            workDir.mkdirs()
            val usePage = effectiveMode != "audio" &&
                effectiveMode != "gif" &&
                effectiveMode != "frame" &&
                InstagramPublicMedia.isPhotoPost(url)
            if (usePage) {
                callbacks.onProgress("Buscando fotos públicas…", 12)
                var pageFiles = downloadInstagramPage(url, workDir)
                if (cancelled.get()) throw Failure("Descarga cancelada.", true)
                if (effectiveMode == "photos") {
                    pageFiles = pageFiles.filter { isImageFile(it) }
                }
                if (pageFiles.isNotEmpty() && pageFiles.none { needsAudioFallback(it) }) {
                    pageFiles = renameInstagramFiles(pageFiles, url)
                    enforceSizeLimit(pageFiles)
                    return publish(pageFiles, ephemeral)
                }
                workDir.listFiles()?.forEach { it.delete() }
            }
            EngineMaintenance.waitUntilReady(context) { cancelled.get() }
            if (cancelled.get()) throw Failure("Descarga cancelada.", true)
            val request = buildRequest(url, mode, workDir)
            val terminalError = downloadWithRetry(request, workDir)
            if (terminalError != null) {
                tryInstagramImageFallback(url, effectiveMode, workDir, terminalError, ephemeral)?.let { return it }
                throw Failure(mapError(terminalError, url))
            }
            callbacks.onProgress("Preparando archivo…", 92)
            var files = collectMedia(workDir)
            if (files.isEmpty()) {
                tryInstagramImageFallback(url, effectiveMode, workDir, null, ephemeral)?.let { return it }
                val message = if (InstagramPublicMedia.isPhotoPost(url)) {
                    "No pude obtener las fotos de esta publicación. Puede ser privada, haber sido eliminada o requerir inicio de sesión."
                } else {
                    "No se pudo obtener el video o la imagen. Puede ser privado, haber sido eliminado o requerir inicio de sesión."
                }
                throw Failure(message)
            }
            files = when (effectiveMode) {
                "photos" -> {
                    val photos = files.filter { isImageFile(it) }.map { sanitizeDownloadedNames(listOf(it)).first() }
                    if (photos.isEmpty()) throw Failure("No se encontraron fotos en esta publicación.")
                    photos
                }
                "frame" -> {
                    val sources = sanitizeDownloadedNames(files)
                    val frames = extractFrames(sources, workDir)
                    if (frames.isEmpty()) throw Failure("No se pudo extraer la portada del video.")
                    frames
                }
                "gif" -> {
                    val sources = sanitizeDownloadedNames(files)
                    val gifs = sources.mapNotNull { toGif(it, workDir) }
                    if (gifs.isEmpty()) throw Failure("No se pudo crear el GIF.")
                    gifs
                }
                else -> sanitizeDownloadedNames(files)
            }
            enforceSizeLimit(files)
            return publish(files, ephemeral)
        } catch (failure: Failure) {
            throw failure
        } catch (exc: Exception) {
            val text = (exc.message ?: exc.toString()).lowercase(Locale.US)
            val ephemeralSize = ephemeral && (
                text.contains("max-filesize") ||
                    text.contains("larger than") ||
                    text.contains("file is larger")
                )
            val message = if (ephemeralSize) "El modo efímero admite hasta 24 MiB." else mapError(exc, url)
            throw Failure(message, cancelled.get() || message.contains("cancelada", ignoreCase = true))
        } finally {
            processId.set(null)
        }
    }

    private fun publish(files: List<File>, ephemeral: Boolean): EngineResult {
        callbacks.onProgress("Preparando archivo…", 92)
        if (ephemeral) {
            val total = files.sumOf { it.length() }
            if (total > MAX_EPHEMERAL_BYTES) {
                throw Failure("El modo efímero admite hasta 24 MiB.")
            }
            val engineFiles = files.map { file ->
                stripMetadata(file)
                EngineFile(
                    path = file.absolutePath,
                    filename = file.name,
                    mimeType = MediaPublisher.mimeOf(file),
                    size = file.length(),
                    poster = posterFor(file),
                    uri = null,
                    duplicate = false,
                )
            }
            callbacks.onProgress("Archivo listo.", 100)
            val message = if (files.size == 1) {
                "Archivo efímero listo. Solo en el visor."
            } else {
                "${files.size} archivos efímeros listos. Solo en el visor."
            }
            return EngineResult(engineFiles, message, emptyList(), emptyList(), true)
        }
        val engineFiles = mutableListOf<EngineFile>()
        val uris = mutableListOf<Uri>()
        val relayFiles = mutableListOf<RelayServer.RelayFile>()
        var allDuplicates = true
        for (file in files) {
            stripMetadata(file)
            val published = MediaPublisher.publish(context, file)
            allDuplicates = allDuplicates && published.duplicate
            val mime = MediaPublisher.mimeOf(file)
            uris.add(published.uri)
            relayFiles.add(
                RelayServer.RelayFile(
                    uri = published.uri,
                    name = published.displayName,
                    mime = mime,
                    size = file.length(),
                ),
            )
            engineFiles.add(
                EngineFile(
                    path = file.absolutePath,
                    filename = published.displayName,
                    mimeType = mime,
                    size = file.length(),
                    poster = posterFor(file),
                    uri = published.uri,
                    duplicate = published.duplicate,
                ),
            )
        }
        callbacks.onProgress("Archivo listo.", 100)
        val message = if (allDuplicates && files.isNotEmpty()) {
            "Ya estaba guardado (Al Toque)."
        } else {
            completionMessage(files)
        }
        return EngineResult(engineFiles, message, uris, relayFiles, false)
    }

    private fun downloadWithRetry(request: YoutubeDLRequest, workDir: File): Throwable? {
        var networkWaits = 0
        var healTries = 0
        while (true) {
            val error = executeYtDlp(request)
            if (error == null) return null
            if (cancelled.get()) throw IllegalStateException("Descarga cancelada.")
            if (isNetworkFailure(error) && !EngineMaintenance.isOnline(context) && networkWaits < MAX_NETWORK_WAITS) {
                networkWaits++
                callbacks.onProgress("Sin conexión. Se descargará al volver la señal…", null)
                if (!waitForNetwork(NETWORK_WAIT_TIMEOUT_MS)) {
                    if (cancelled.get()) throw IllegalStateException("Descarga cancelada.")
                    throw IllegalStateException("No hay conexión a internet.")
                }
                continue
            }
            if (healTries < 1 && looksLikeExtractorFailure(error)) {
                healTries++
                callbacks.onProgress("Actualizando motor…", 8)
                if (EngineMaintenance.updateNow(context)) {
                    context.getSharedPreferences("altoque_engine", Context.MODE_PRIVATE)
                        .edit()
                        .putLong("last_update", System.currentTimeMillis())
                        .apply()
                    if (cancelled.get()) throw IllegalStateException("Descarga cancelada.")
                    workDir.listFiles()?.forEach { it.delete() }
                    callbacks.onProgress("Reintentando…", 10)
                    continue
                }
            }
            return error
        }
    }

    private fun executeYtDlp(request: YoutubeDLRequest): Throwable? {
        val done = CountDownLatch(1)
        val error = AtomicReference<Throwable?>(null)
        YoutubeDL.getInstance().download(
            request,
            null,
            { progress: Float, _: Long, _: String ->
                val percent = progress.toInt()
                callbacks.onProgress("Descargando…", if (percent >= 0) minOf(percent, 90) else null)
            },
            { id: String -> processId.set(id) },
            { _: YoutubeDLResponse -> done.countDown() },
            { err: Throwable ->
                error.set(err)
                done.countDown()
            },
        )
        if (!done.await(10, TimeUnit.MINUTES)) {
            processId.getAndSet(null)?.let { id ->
                runCatching { YoutubeDL.getInstance().destroyProcessById(id) }
            }
            throw IllegalStateException("La descarga tardó demasiado.")
        }
        if (cancelled.get()) throw IllegalStateException("Descarga cancelada.")
        return error.get()
    }

    private fun tryInstagramImageFallback(
        url: String,
        mode: String,
        workDir: File,
        error: Throwable?,
        ephemeral: Boolean,
    ): EngineResult? {
        if (mode == "audio" || mode == "gif" || mode == "frame" || mode == "photos") return null
        if (!url.contains("instagram.com", ignoreCase = true)) return null
        val text = (error?.message ?: error?.toString() ?: "").lowercase(Locale.US)
        val imageMiss = error == null ||
            text.contains("no video") ||
            text.contains("there is no video") ||
            text.contains("image post")
        if (!imageMiss && !InstagramPublicMedia.isPhotoPost(url)) return null
        callbacks.onProgress("Buscando fotos públicas…", 20)
        val files = downloadInstagramPage(url, workDir)
        if (cancelled.get()) throw IllegalStateException("Descarga cancelada.")
        if (files.isEmpty()) return null
        val renamed = renameInstagramFiles(files, url)
        enforceSizeLimit(renamed)
        return publish(renamed, ephemeral)
    }

    private fun downloadInstagramPage(url: String, workDir: File): List<File> {
        return try {
            InstagramPublicMedia.download(url, workDir, { cancelled.get() }) { done, total ->
                val percent = if (total > 0) 20 + ((done * 70) / total) else 20
                callbacks.onProgress("Descargando…", percent)
            }
        } catch (exc: Exception) {
            if (cancelled.get() || (exc.message ?: "").contains("cancel", ignoreCase = true)) {
                cancelled.set(true)
            }
            emptyList()
        }
    }

    private fun completionMessage(files: List<File>): String {
        val mime = files.firstOrNull()?.let { MediaPublisher.mimeOf(it) } ?: ""
        val destination = when {
            mime.startsWith("image/") || mime.startsWith("video/") -> "tu galería"
            mime.startsWith("audio/") -> "Música"
            else -> "Descargas"
        }
        val prefix = if (files.size == 1) "Archivo guardado" else "${files.size} archivos guardados"
        return "$prefix en $destination (Al Toque)."
    }

    private fun stripMetadata(file: File) {
        val mime = MediaPublisher.mimeOf(file)
        try {
            when {
                mime.startsWith("image/") && mime != "image/gif" -> stripImageMetadata(file)
                mime.startsWith("video/") || mime.startsWith("audio/") -> stripMediaMetadata(file)
            }
        } catch (_: Exception) {
            // Metadata removal is best-effort; keep the original file if it fails.
        }
    }

    private fun stripImageMetadata(file: File) {
        val exif = ExifInterface(file.absolutePath)
        for (tag in SENSITIVE_EXIF_TAGS) {
            exif.setAttribute(tag, null)
        }
        exif.saveAttributes()
    }

    private fun stripMediaMetadata(file: File) {
        val temp = File(file.parentFile, ".clean-${file.name}")
        val ok = runFfmpeg(
            listOf("-i", file.absolutePath, "-map_metadata", "-1", "-c", "copy", temp.absolutePath),
        )
        if (ok && temp.exists() && temp.length() > 0L) {
            if (file.delete()) {
                if (!temp.renameTo(file)) temp.delete()
            } else {
                temp.delete()
            }
        } else {
            temp.delete()
        }
    }

    private fun posterFor(file: File): String? {
        val mime = MediaPublisher.mimeOf(file)
        return when {
            mime.startsWith("video/") -> videoPoster(file)
            mime.startsWith("image/") && file.length() > IMAGE_POSTER_THRESHOLD -> imagePoster(file)
            else -> null
        }
    }

    private fun videoPoster(file: File): String? {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(file.absolutePath)
            val frame = retriever.getFrameAtTime(500_000L, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
                ?: retriever.getFrameAtTime(0L)
                ?: return null
            encodePoster(frame)
        } catch (_: Exception) {
            null
        } finally {
            runCatching { retriever.release() }
        }
    }

    private fun imagePoster(file: File): String? {
        return try {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(file.absolutePath, bounds)
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
            var sample = 1
            while (bounds.outWidth / sample > 1280 || bounds.outHeight / sample > 1280) {
                sample *= 2
            }
            val bitmap = BitmapFactory.decodeFile(
                file.absolutePath,
                BitmapFactory.Options().apply { inSampleSize = sample },
            ) ?: return null
            encodePoster(bitmap)
        } catch (_: Exception) {
            null
        }
    }

    private fun encodePoster(source: Bitmap): String? {
        if (source.width <= 0 || source.height <= 0) return null
        val scales = intArrayOf(480, 360, 280, 220)
        val qualities = intArrayOf(68, 55)
        for (maxSize in scales) {
            val ratio = minOf(1f, maxSize.toFloat() / maxOf(source.width, source.height))
            val width = maxOf(1, (source.width * ratio).toInt())
            val height = maxOf(1, (source.height * ratio).toInt())
            val scaled = Bitmap.createScaledBitmap(source, width, height, true)
            for (quality in qualities) {
                val out = ByteArrayOutputStream()
                if (!scaled.compress(Bitmap.CompressFormat.JPEG, quality, out)) continue
                val encoded = Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
                if (encoded.length <= MAX_POSTER_CHARS) {
                    return "data:image/jpeg;base64,$encoded"
                }
            }
        }
        return null
    }

    private fun extractFrames(files: List<File>, workDir: File): List<File> {
        val frames = mutableListOf<File>()
        for (file in files) {
            if (!isVideoFile(file)) continue
            val output = File(workDir, "${file.nameWithoutExtension}.jpg")
            val frame = videoFrame(file) ?: continue
            try {
                val scaled = scaleBitmap(frame, 1920)
                FileOutputStream(output).use { out ->
                    scaled.compress(Bitmap.CompressFormat.JPEG, 90, out)
                }
                if (output.exists() && output.length() > 0L) {
                    frames.add(output)
                }
            } catch (_: Exception) {
                output.delete()
            }
        }
        return frames
    }

    private fun videoFrame(file: File): Bitmap? {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(file.absolutePath)
            val duration = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)
                ?.toLongOrNull() ?: 0L
            val timeUs = if (duration > 0L) minOf(duration / 10, 1000L) * 1000L else 500_000L
            retriever.getFrameAtTime(timeUs, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
                ?: retriever.getFrameAtTime(0L)
        } catch (_: Exception) {
            null
        } finally {
            runCatching { retriever.release() }
        }
    }

    private fun scaleBitmap(source: Bitmap, maxSize: Int): Bitmap {
        val ratio = minOf(1f, maxSize.toFloat() / maxOf(source.width, source.height))
        if (ratio >= 1f) return source
        return Bitmap.createScaledBitmap(
            source,
            maxOf(1, (source.width * ratio).toInt()),
            maxOf(1, (source.height * ratio).toInt()),
            true,
        )
    }

    private fun toGif(source: File, workDir: File): File? {
        if (!isVideoFile(source)) return null
        val output = File(workDir, "${source.nameWithoutExtension}.gif")
        val filter = "fps=10,scale=360:-2:flags=lanczos," +
            "split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer"
        val ok = runFfmpeg(
            listOf(
                "-i",
                source.absolutePath,
                "-t",
                "6",
                "-vf",
                filter,
                "-loop",
                "0",
                output.absolutePath,
            ),
        )
        return output.takeIf { ok && it.exists() && it.length() > 0L }
    }

    @Synchronized
    private fun ffmpegBinary(): File? {
        if (ffmpegChecked) return ffmpegPath
        ffmpegChecked = true
        val candidates = mutableListOf<File>()
        candidates.add(File(context.applicationInfo.nativeLibraryDir, "libffmpeg.so"))
        val unpacked = File(context.noBackupFilesDir, "youtubeDl-android/packages/ffmpeg")
        if (unpacked.exists()) {
            unpacked.walkTopDown().forEach { file ->
                if (file.isFile && (file.name == "ffmpeg" || file.name == "libffmpeg.so")) {
                    candidates.add(file)
                }
            }
        }
        ffmpegPath = candidates.firstOrNull { it.exists() && it.canExecute() }
            ?: candidates.firstOrNull { it.exists() }?.also { file ->
                runCatching { file.setExecutable(true) }
            }
        return ffmpegPath
    }

    private fun runFfmpeg(args: List<String>): Boolean {
        val binary = ffmpegBinary() ?: return false
        return try {
            val log = File(context.cacheDir, "altoque-ffmpeg.log")
            val builder = ProcessBuilder(
                listOf(binary.absolutePath, "-y", "-hide_banner", "-loglevel", "error") + args,
            )
                .redirectErrorStream(true)
                .redirectOutput(log)
            val libDir = context.applicationInfo.nativeLibraryDir
            val currentLibPath = builder.environment()["LD_LIBRARY_PATH"]
            builder.environment()["LD_LIBRARY_PATH"] =
                if (currentLibPath.isNullOrEmpty()) libDir else "$libDir:$currentLibPath"
            val process = builder.start()
            val finished = process.waitFor(120, TimeUnit.SECONDS)
            if (!finished) {
                process.destroyForcibly()
                return false
            }
            process.exitValue() == 0
        } catch (_: Exception) {
            false
        }
    }

    private fun sanitizeDownloadedNames(files: List<File>): List<File> =
        files.map { file ->
            val clean = sanitizeFilename(file.name)
            if (clean == file.name) file else renameInWorkDir(file, clean)
        }

    private fun sanitizeFilename(name: String): String {
        val dot = name.lastIndexOf('.')
        val ext = if (dot > 0) name.substring(dot + 1).lowercase(Locale.US) else ""
        var base = if (dot > 0) name.substring(0, dot) else name
        base = base.replace(Regex("[\\\\/:*?\"<>|\\p{Cntrl}]"), " ")
            .replace(Regex("\\s+"), " ")
            .trim(' ', '.', '-', '_')
        if (base.length > 110) base = base.substring(0, 110).trim()
        if (base.isEmpty()) base = "Al Toque"
        return if (ext.isEmpty()) base else "$base.$ext"
    }

    private fun renameInWorkDir(file: File, name: String): File {
        var target = File(file.parentFile, name)
        if (target == file) return file
        val dot = name.lastIndexOf('.')
        val stem = if (dot > 0) name.substring(0, dot) else name
        val ext = if (dot > 0) name.substring(dot) else ""
        var index = 1
        while (target.exists()) {
            target = File(file.parentFile, "$stem ($index)$ext")
            index++
        }
        return if (file.renameTo(target)) target else file
    }

    private fun renameInstagramFiles(files: List<File>, url: String): List<File> {
        val code = INSTAGRAM_CODE.find(url)?.groupValues?.getOrNull(1) ?: "Instagram"
        val multi = files.size > 1
        return files.mapIndexed { index, file ->
            val ext = file.extension.lowercase(Locale.US)
            val suffix = if (multi) " - " + String.format(Locale.US, "%02d", index + 1) else ""
            val raw = "Instagram - $code$suffix" + if (ext.isEmpty()) "" else ".$ext"
            renameInWorkDir(file, sanitizeFilename(raw))
        }
    }

    private fun isImageFile(file: File): Boolean =
        IMAGE_EXT.any { file.name.lowercase(Locale.US).endsWith(it) }

    private fun isVideoFile(file: File): Boolean =
        VIDEO_EXT.any { file.name.lowercase(Locale.US).endsWith(it) }

    private fun needsAudioFallback(file: File): Boolean {
        if (!isVideoFile(file)) return false
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(file.absolutePath)
            retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) != "yes"
        } catch (_: Exception) {
            true
        } finally {
            retriever.release()
        }
    }

    private fun buildRequest(url: String, mode: String, workDir: File): YoutubeDLRequest {
        val request = YoutubeDLRequest(url)
        request.addOption(
            "-o",
            File(
                workDir,
                "%(uploader,creator,channel,extractor)s - %(title,description,id)s [%(id)s].%(ext)s",
            ).absolutePath,
        )
        request.addOption("--no-mtime")
        request.addOption("--continue")
        request.addOption("--socket-timeout", "20")
        request.addOption("--retries", "2")
        request.addOption("--playlist-end", "20")
        request.addOption("--max-filesize", if (mode == "ephemeral") "24M" else "500M")
        request.addOption("--output-na-placeholder", "Al Toque")
        when (mode) {
            "audio" -> {
                request.addOption("-x")
                request.addOption("--audio-format", "m4a")
            }
            "compact", "gif", "frame", "ephemeral" -> {
                request.addOption("-f", "bv[height<=720]+ba/b[height<=720]/bv+ba/b")
                request.addOption("--merge-output-format", "mp4")
            }
            else -> {
                request.addOption("-f", FORMAT_AUTO)
                request.addOption("--merge-output-format", "mp4")
            }
        }
        return request
    }

    private fun workRoot(): File =
        context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: context.filesDir

    private fun ensureFreeSpace() {
        val stats = StatFs(workRoot().path)
        if (stats.availableBytes < MIN_FREE_BYTES) {
            throw IllegalStateException("No hay suficiente espacio libre en el dispositivo.")
        }
    }

    private fun enforceSizeLimit(files: List<File>) {
        var total = 0L
        for (file in files) total += file.length()
        if (total > MAX_JOB_BYTES) {
            throw IllegalStateException("El archivo supera el tamaño máximo permitido.")
        }
    }

    private fun collectMedia(dir: File): List<File> {
        return dir.listFiles()
            ?.filter { file ->
                file.isFile && MEDIA_EXT.any { file.name.lowercase(Locale.US).endsWith(it) }
            }
            ?.sortedBy { it.name }
            ?: emptyList()
    }

    private fun waitForNetwork(maxMs: Long): Boolean {
        val deadline = System.currentTimeMillis() + maxMs
        while (System.currentTimeMillis() < deadline) {
            if (cancelled.get()) return false
            if (EngineMaintenance.isOnline(context)) return true
            try {
                Thread.sleep(500)
            } catch (_: InterruptedException) {
                return false
            }
        }
        return EngineMaintenance.isOnline(context)
    }

    private fun isNetworkFailure(error: Throwable): Boolean {
        val text = (error.message ?: error.toString()).lowercase(Locale.US)
        return text.contains("unable to download webpage") ||
            text.contains("failed to resolve") ||
            text.contains("name or service not known") ||
            text.contains("nodename nor servname") ||
            text.contains("network is unreachable") ||
            text.contains("temporary failure in name resolution") ||
            text.contains("connection timed out") ||
            text.contains("timed out") ||
            text.contains("connection reset") ||
            text.contains("connection refused") ||
            text.contains("no route to host") ||
            text.contains("unknownhost") ||
            text.contains("urlopen error") ||
            text.contains("network")
    }

    private fun looksLikeExtractorFailure(error: Throwable): Boolean {
        val text = (error.message ?: error.toString()).lowercase(Locale.US)
        if (text.contains("private") ||
            text.contains("login") ||
            text.contains("sign in") ||
            text.contains("not available to everyone") ||
            text.contains("404") ||
            text.contains("not found")
        ) {
            return false
        }
        return text.contains("unable to extract") ||
            text.contains("no video formats") ||
            text.contains("failed to extract") ||
            text.contains("requested format is not available") ||
            text.contains("not a bot") ||
            text.contains("http error") ||
            text.contains("unable to download webpage") ||
            text.contains("unsupported url") ||
            text.contains("sign in to confirm")
    }

    private fun mapError(error: Throwable, url: String = ""): String {
        val text = (error.message ?: error.toString()).lowercase(Locale.US)
        val who = platformLabel(url) ?: "La plataforma"
        return when {
            text.contains("cancel") -> "Descarga cancelada."
            text.contains("espacio libre") -> "No hay suficiente espacio libre en el dispositivo."
            text.contains("tamaño máximo") || text.contains("max-filesize") ||
                text.contains("larger than") || text.contains("file is larger") ->
                "El archivo supera el tamaño máximo permitido."
            text.contains("efímero") -> "El modo efímero admite hasta 24 MiB."
            text.contains("no hay conexión") -> "No hay conexión a internet."
            text.contains("tardó demasiado") || text.contains("tardo demasiado") ->
                "La descarga tardó demasiado."
            text.contains("no se encontraron fotos") ->
                "No se encontraron fotos en esta publicación. Puede ser privada o requerir inicio de sesión."
            text.contains("portada") -> "No se pudo extraer la portada del video."
            text.contains("gif") -> "No se pudo crear el GIF."
            text.contains("extractor no está disponible") ->
                "El motor de descarga no está listo. Espera unos segundos e inténtalo de nuevo."
            hasAny(
                text,
                "not a bot",
                "captcha",
                "confirm you're not a bot",
                "confirm you’re not a bot",
                "sign in to confirm you're not a bot",
                "sign in to confirm you’re not a bot",
                "javascript runtime",
                "js runtime",
                "no supported javascript",
                "verification required",
                "are you a robot",
                "human verification",
            ) -> "$who pidió una verificación (captcha). Espera unos minutos e inténtalo de nuevo."
            hasAny(
                text,
                "confirm your age",
                "confirm you are 18",
                "age-restricted",
                "age restricted",
                "age gate",
                "sign in to confirm your age",
                "inappropriate for some users",
                "restricted by age",
                "age verification",
                "may be inappropriate",
            ) -> "Este contenido tiene restricción de edad y no se puede descargar sin iniciar sesión."
            hasAny(
                text,
                "not available in your country",
                "not available in your region",
                "geo-restricted",
                "geo restricted",
                "georestricted",
                "blocked it in your country",
                "not available from your location",
                "region-locked",
                "region locked",
            ) -> "Este contenido no está disponible en tu región."
            hasAny(
                text,
                "private account",
                "account is private",
                "this account is private",
                "this post is private",
                "post is private",
                "private video",
                "video is private",
                "content is private",
                "private profile",
                "private content",
                "followers only",
                "followers-only",
                "friends only",
                "only visible to",
                "solo para seguidores",
                "solo seguidores",
            ) -> "Esta publicación es privada. Al Toque solo puede descargar contenido público."
            hasAny(
                text,
                "login required",
                "login_required",
                "log in to",
                "login to",
                "sign in",
                "signin",
                "cookies",
                "checkpoint_required",
                "checkpoint required",
                "challenge_required",
                "challenge required",
                "consent_required",
                "requires authentication",
                "authentication required",
                "unauthorized",
                "401",
                "session has expired",
                "not logged in",
                "must be logged in",
            ) -> {
                if (platformLabel(url) == "Instagram") {
                    "Instagram pidió iniciar sesión o limitó el acceso a esta publicación. " +
                        "Asegúrate de que sea pública e inténtalo de nuevo más tarde; " +
                        "Al Toque no usa cuentas ni cookies."
                } else {
                    "$who pidió iniciar sesión para ver esta publicación. " +
                        "Al Toque solo descarga contenido público, sin cuentas ni cookies."
                }
            }
            hasAny(
                text,
                "rate-limit",
                "rate limit",
                "too many requests",
                "429",
                "please wait a few minutes",
                "blocked your ip",
                "ip address is blocked",
                "ip blocked",
                "http error 403",
                "403 forbidden",
                "forbidden",
                "access denied",
                "temporarily blocked",
                "try again later",
            ) -> "$who limitó o bloqueó temporalmente la descarga. Espera unos minutos e inténtalo de nuevo."
            hasAny(
                text,
                "isn't available to everyone",
                "is not available to everyone",
                "not available to everyone",
                "can't be seen by certain audiences",
                "cannot be seen by certain audiences",
                "some audience members",
                "restricted video",
                "restricted profile",
                "limited audience",
            ) -> "Este contenido tiene audiencia restringida y no es visible para todos. Al Toque solo descarga contenido público."
            hasAny(
                text,
                "404",
                "410",
                "gone",
                "not found",
                "does not exist",
                "doesn't exist",
                "no longer available",
                "no longer exists",
                "has been removed",
                "was removed",
                "removed by",
                "has been deleted",
                "was deleted",
                "video unavailable",
                "this video is unavailable",
                "content isn't available",
                "content is not available",
                "post is unavailable",
                "this post is unavailable",
                "page isn't available",
                "page not found",
                "link you followed may be broken",
                "sorry, this page",
                "isn't available",
                "is not available",
                "unavailable",
                "expired",
            ) -> "La publicación no está disponible: puede haber sido eliminada, ser privada o requerir inicio de sesión."
            hasAny(
                text,
                "requested format is not available",
                "format is not available",
                "no suitable format",
            ) -> "No hay un formato compatible con audio para esta publicación. Prueba con la opción Original o Compacto."
            hasAny(
                text,
                "no video formats",
                "there is no video",
                "no video",
                "no downloadable video",
                "image post",
                "no media",
                "no formats found",
                "nothing to download",
            ) -> if (InstagramPublicMedia.isPhotoPost(url)) {
                "No pude obtener las fotos de esta publicación. Puede ser privada o requerir inicio de sesión."
            } else {
                "No se encontró un video o imagen descargable en esta publicación. " +
                    "Puede ser solo texto, ser privada o requerir inicio de sesión."
            }
            hasAny(
                text,
                "timed out",
                "timeout",
                "connection timed out",
                "connection reset",
                "connection refused",
                "connection aborted",
                "failed to resolve",
                "name or service not known",
                "nodename nor servname",
                "temporary failure in name resolution",
                "network is unreachable",
                "no route to host",
                "unknownhost",
                "urlopen error",
                "ssl",
                "handshake",
                "network error",
                "network",
                "unable to download webpage",
                "unable to download video data",
            ) -> "No se pudo conectar con la plataforma. Revisa tu conexión e inténtalo de nuevo."
            hasAny(
                text,
                "unable to extract",
                "failed to extract",
                "unable to recognize",
                "failed to recognize",
                "unsupported url",
                "no suitable extractor",
                "unable to parse",
                "unexpected response",
                "empty media response",
                "unable to extract data",
                "player response",
                "signature extraction failed",
                "nsig",
                "unable to decode",
                "unsupported",
                "not implemented",
                "compatibility",
            ) -> "La plataforma cambió o este enlace no es compatible con el motor actual. " +
                "La app ya intentó actualizar el motor; si sigue fallando, prueba más tarde o con otro enlace público."
            else -> "No se pudo descargar este enlace. Puede ser un problema de compatibilidad " +
                "con la plataforma; inténtalo de nuevo o prueba con otro enlace público."
        }
    }

    private fun hasAny(text: String, vararg needles: String): Boolean =
        needles.any { needle -> text.contains(needle) }

    private fun platformLabel(url: String): String? = when {
        url.contains("instagram.com", ignoreCase = true) -> "Instagram"
        url.contains("tiktok.com", ignoreCase = true) -> "TikTok"
        url.contains("facebook.com", ignoreCase = true) ||
            url.contains("fb.watch", ignoreCase = true) ||
            url.contains("fb.me", ignoreCase = true) -> "Facebook"
        url.contains("x.com", ignoreCase = true) ||
            url.contains("twitter.com", ignoreCase = true) ||
            url.contains("t.co", ignoreCase = true) -> "X"
        url.contains("threads.net", ignoreCase = true) ||
            url.contains("threads.com", ignoreCase = true) -> "Threads"
        url.contains("pinterest.", ignoreCase = true) ||
            url.contains("pin.it", ignoreCase = true) -> "Pinterest"
        url.contains("reddit.com", ignoreCase = true) ||
            url.contains("redd.it", ignoreCase = true) -> "Reddit"
        url.contains("vimeo.com", ignoreCase = true) -> "Vimeo"
        url.contains("bsky.app", ignoreCase = true) -> "Bluesky"
        url.contains("youtube.com", ignoreCase = true) ||
            url.contains("youtu.be", ignoreCase = true) -> "YouTube"
        else -> null
    }

    companion object {
        private const val MAX_NETWORK_WAITS = 3
        private const val NETWORK_WAIT_TIMEOUT_MS = 10L * 60 * 1000
        private const val MAX_JOB_BYTES = 500L * 1024 * 1024
        const val MAX_EPHEMERAL_BYTES = 24L * 1024 * 1024
        private const val MIN_FREE_BYTES = 250L * 1024 * 1024
        private const val MAX_POSTER_CHARS = 60_000
        private const val IMAGE_POSTER_THRESHOLD = 8L * 1024 * 1024
        private val INSTAGRAM_CODE = Regex("""/(?:p|reel|tv)/([\w-]+)""", RegexOption.IGNORE_CASE)
        private val SENSITIVE_EXIF_TAGS = listOf(
            ExifInterface.TAG_GPS_LATITUDE,
            ExifInterface.TAG_GPS_LATITUDE_REF,
            ExifInterface.TAG_GPS_LONGITUDE,
            ExifInterface.TAG_GPS_LONGITUDE_REF,
            ExifInterface.TAG_GPS_ALTITUDE,
            ExifInterface.TAG_GPS_ALTITUDE_REF,
            ExifInterface.TAG_GPS_TIMESTAMP,
            ExifInterface.TAG_GPS_DATESTAMP,
            ExifInterface.TAG_GPS_PROCESSING_METHOD,
            ExifInterface.TAG_GPS_AREA_INFORMATION,
            ExifInterface.TAG_GPS_SPEED,
            ExifInterface.TAG_GPS_SPEED_REF,
            ExifInterface.TAG_GPS_TRACK,
            ExifInterface.TAG_GPS_TRACK_REF,
            ExifInterface.TAG_GPS_IMG_DIRECTION,
            ExifInterface.TAG_GPS_IMG_DIRECTION_REF,
            ExifInterface.TAG_GPS_DEST_BEARING,
            ExifInterface.TAG_GPS_DEST_BEARING_REF,
            ExifInterface.TAG_GPS_DEST_DISTANCE,
            ExifInterface.TAG_GPS_DEST_DISTANCE_REF,
            ExifInterface.TAG_GPS_DEST_LATITUDE,
            ExifInterface.TAG_GPS_DEST_LATITUDE_REF,
            ExifInterface.TAG_GPS_DEST_LONGITUDE,
            ExifInterface.TAG_GPS_DEST_LONGITUDE_REF,
            ExifInterface.TAG_GPS_H_POSITIONING_ERROR,
            ExifInterface.TAG_GPS_VERSION_ID,
            ExifInterface.TAG_GPS_SATELLITES,
            ExifInterface.TAG_GPS_STATUS,
            ExifInterface.TAG_GPS_MEASURE_MODE,
            ExifInterface.TAG_GPS_DOP,
            ExifInterface.TAG_MAKE,
            ExifInterface.TAG_MODEL,
            ExifInterface.TAG_SOFTWARE,
            ExifInterface.TAG_DATETIME,
            ExifInterface.TAG_DATETIME_ORIGINAL,
            ExifInterface.TAG_DATETIME_DIGITIZED,
            ExifInterface.TAG_ARTIST,
            ExifInterface.TAG_COPYRIGHT,
            ExifInterface.TAG_USER_COMMENT,
            ExifInterface.TAG_IMAGE_UNIQUE_ID,
            ExifInterface.TAG_BODY_SERIAL_NUMBER,
            ExifInterface.TAG_LENS_MAKE,
            ExifInterface.TAG_LENS_MODEL,
            ExifInterface.TAG_LENS_SERIAL_NUMBER,
        )
        private const val FORMAT_AUTO =
            "bv*[vcodec~='^(avc|h264)']+ba[acodec~='^(aac|mp4a)']/" +
                "b[ext=mp4][vcodec~='^(avc|h264)'][acodec~='^(aac|mp4a)']/" +
                "bv*[vcodec~='^(avc|h264)']+ba[acodec!=none]/" +
                "b[ext=mp4][acodec!=?none]/" +
                "bv+ba[acodec~='^(aac|mp4a)']/" +
                "bv+ba[acodec!=none]/" +
                "b[acodec!=?none]"
        private val IMAGE_EXT = listOf(".jpg", ".jpeg", ".png", ".webp", ".gif")
        private val VIDEO_EXT = listOf(".mp4", ".webm", ".mkv", ".mov", ".m4v", ".3gp")
        private val MEDIA_EXT = listOf(
            ".mp4", ".webm", ".mkv", ".mov", ".m4v", ".3gp",
            ".m4a", ".mp3", ".jpg", ".jpeg", ".png", ".webp", ".gif",
        )
    }
}
