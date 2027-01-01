package com.altoque.app

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.util.Base64
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.farimarwat.commons.YoutubeDLRequest
import com.farimarwat.library.YoutubeDL
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

@CapacitorPlugin(name = "AltoqueDownloader")
class AltoqueDownloaderPlugin : Plugin() {
    private val ready = AtomicBoolean(false)
    private val initializing = AtomicBoolean(false)
    private val processId = AtomicReference<String?>(null)
    private val cancelled = AtomicBoolean(false)
    private val busy = AtomicBoolean(false)
    private val activeWorkDir = AtomicReference<File?>(null)

    override fun load() {
        ensureEngine()
        Thread({ cleanStaleWorkDirs() }, "altoque-cleanup").start()
        emitShare(ShareStore.peek())
    }

    @PluginMethod
    fun getSharedText(call: PluginCall) {
        val ret = JSObject()
        ret.put("text", ShareStore.take())
        call.resolve(ret)
    }

    @PluginMethod
    fun cleanup(call: PluginCall) {
        Thread({
            cleanStaleWorkDirs()
            call.resolve()
        }, "altoque-cleanup").start()
    }

    @PluginMethod
    fun cancel(call: PluginCall) {
        cancelled.set(true)
        DownloadService.update(context, "Cancelando…", null)
        processId.getAndSet(null)?.let { id ->
            runCatching { YoutubeDL.getInstance().destroyProcessById(id) }
        }
        call.resolve()
    }

    @PluginMethod
    fun download(call: PluginCall) {
        val url = call.getString("url").orEmpty().trim()
        PublicationUrl.errorFor(url)?.let { message ->
            call.reject(message)
            return
        }
        if (!busy.compareAndSet(false, true)) {
            call.reject("Ya hay una descarga en curso.")
            return
        }
        val mode = call.getString("mode") ?: "auto"
        cancelled.set(false)
        requestRuntimePermissions()
        DownloadService.start(context, "Preparando descarga…")
        notifyProgress("Detectando contenido…", 4)
        Thread({ runDownload(call, url, mode) }, "altoque-download").start()
    }

    fun emitShare(text: String?) {
        if (text.isNullOrEmpty()) {
            return
        }
        val payload = JSObject()
        payload.put("text", text)
        notifyListeners("share", payload)
    }

    private fun requestRuntimePermissions() {
        val activity = getActivity() ?: return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            runCatching {
                ActivityCompat.requestPermissions(
                    activity,
                    arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                    NOTIFICATION_REQUEST,
                )
            }
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.WRITE_EXTERNAL_STORAGE) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            runCatching {
                ActivityCompat.requestPermissions(
                    activity,
                    arrayOf(Manifest.permission.WRITE_EXTERNAL_STORAGE),
                    STORAGE_REQUEST,
                )
            }
        }
    }

    private fun runDownload(call: PluginCall, url: String, mode: String) {
        var completed = false
        try {
            if (cancelled.get()) {
                call.reject("Descarga cancelada.")
                return
            }
            ensureFreeSpace()
            cleanStaleWorkDirs()
            val workDir = newWorkDir()
            activeWorkDir.set(workDir)
            if (mode != "audio" && InstagramPublicMedia.isPhotoPost(url)) {
                notifyProgress("Buscando fotos públicas…", 12)
                val pageFiles = downloadInstagramPage(url, workDir)
                if (cancelled.get()) {
                    call.reject("Descarga cancelada.")
                    return
                }
                if (pageFiles.isNotEmpty() && pageFiles.none { needsAudioFallback(it) }) {
                    enforceSizeLimit(pageFiles)
                    publishAndResolve(call, pageFiles)
                    completed = true
                    return
                }
                workDir.listFiles()?.forEach { it.delete() }
            }
            waitUntilReady()
            if (cancelled.get()) {
                call.reject("Descarga cancelada.")
                return
            }
            val request = buildRequest(url, mode, workDir)
            val done = CountDownLatch(1)
            val error = AtomicReference<Throwable?>(null)
            YoutubeDL.getInstance().download(
                request,
                null,
                { progress: Float, _: Long, _: String ->
                    val percent = progress.toInt()
                    notifyProgress("Descargando…", if (percent >= 0) minOf(percent, 90) else null)
                },
                { id: String -> processId.set(id) },
                { _: com.farimarwat.commons.YoutubeDLResponse -> done.countDown() },
                { err: Throwable ->
                    error.set(err)
                    done.countDown()
                },
            )
            if (!done.await(10, TimeUnit.MINUTES)) {
                cancelProcess()
                call.reject("La descarga tardó demasiado.")
                return
            }
            if (cancelled.get()) {
                call.reject("Descarga cancelada.")
                return
            }
            error.get()?.let {
                if (tryInstagramImageFallback(call, url, mode, workDir, it)) {
                    completed = true
                    return
                }
                call.reject(mapError(it, url))
                return
            }
            notifyProgress("Preparando archivo…", 92)
            val files = collectMedia(workDir)
            if (files.isEmpty()) {
                if (tryInstagramImageFallback(call, url, mode, workDir, null)) {
                    completed = true
                    return
                }
                call.reject(
                    if (InstagramPublicMedia.isPhotoPost(url)) {
                        "No pude obtener las fotos de esta publicación."
                    } else {
                        "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado."
                    },
                )
                return
            }
            enforceSizeLimit(files)
            publishAndResolve(call, files)
            completed = true
        } catch (exc: Exception) {
            call.reject(mapError(exc, url))
        } finally {
            processId.set(null)
            activeWorkDir.set(null)
            busy.set(false)
            if (!completed) {
                DownloadService.stop(context)
            }
        }
    }

    private fun tryInstagramImageFallback(
        call: PluginCall,
        url: String,
        mode: String,
        workDir: File,
        error: Throwable?,
    ): Boolean {
        if (mode == "audio" || !url.contains("instagram.com", ignoreCase = true)) {
            return false
        }
        val text = (error?.message ?: error?.toString() ?: "").lowercase(Locale.US)
        val imageMiss = error == null ||
            text.contains("no video") ||
            text.contains("there is no video") ||
            text.contains("image post")
        if (!imageMiss && !InstagramPublicMedia.isPhotoPost(url)) {
            return false
        }
        notifyProgress("Buscando fotos públicas…", 20)
        val files = downloadInstagramPage(url, workDir)
        if (cancelled.get()) {
            call.reject("Descarga cancelada.")
            return true
        }
        if (files.isEmpty()) {
            return false
        }
        enforceSizeLimit(files)
        publishAndResolve(call, files)
        return true
    }

    private fun downloadInstagramPage(url: String, workDir: File): List<File> {
        return try {
            InstagramPublicMedia.download(url, workDir, { cancelled.get() }) { done, total ->
                val percent = if (total > 0) 20 + ((done * 70) / total) else 20
                notifyProgress("Descargando…", percent)
            }
        } catch (exc: Exception) {
            if (cancelled.get() || (exc.message ?: "").contains("cancel", ignoreCase = true)) {
                cancelled.set(true)
            }
            emptyList()
        }
    }

    private fun publishAndResolve(call: PluginCall, files: List<File>) {
        notifyProgress("Preparando archivo…", 92)
        val payload = JSArray()
        val uris = mutableListOf<Uri>()
        for (file in files) {
            val uri = MediaPublisher.publish(context, file)
            uris.add(uri)
            val item = JSObject()
            item.put("path", file.absolutePath)
            item.put("webPath", file.absolutePath)
            item.put("filename", file.name)
            item.put("mimeType", MediaPublisher.mimeOf(file))
            item.put("size", file.length())
            posterFor(file)?.let { poster -> item.put("poster", poster) }
            payload.put(item)
        }
        val ret = JSObject()
        ret.put("files", payload)
        notifyProgress("Archivo listo.", 100)
        DownloadService.finish(context, completionMessage(files), uris)
        call.resolve(ret)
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

    private fun needsAudioFallback(file: File): Boolean {
        val name = file.name.lowercase(Locale.US)
        if (!name.endsWith(".mp4") && !name.endsWith(".webm") && !name.endsWith(".mov")) {
            return false
        }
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
        request.addOption("-o", File(workDir, "%(id)s.%(ext)s").absolutePath)
        request.addOption("--no-mtime")
        request.addOption("--socket-timeout", "20")
        request.addOption("--retries", "2")
        request.addOption("--playlist-end", "20")
        request.addOption("--max-filesize", "500M")
        when (mode) {
            "audio" -> {
                request.addOption("-x")
                request.addOption("--audio-format", "m4a")
            }
            "compact" -> {
                request.addOption("-f", "bv[height<=720]+ba/b[height<=720]")
                request.addOption("--merge-output-format", "mp4")
            }
            else -> {
                request.addOption("-f", FORMAT_AUTO)
                request.addOption("--merge-output-format", "mp4")
            }
        }
        return request
    }

    private fun ensureEngine() {
        if (ready.get() || !initializing.compareAndSet(false, true)) {
            return
        }
        YoutubeDL.getInstance().init(
            context.applicationContext,
            true,
            false,
            { _: YoutubeDL ->
                ready.set(true)
                initializing.set(false)
            },
            { _: Throwable ->
                initializing.set(false)
            },
        )
    }

    private fun waitUntilReady() {
        ensureEngine()
        val deadline = System.currentTimeMillis() + 60_000
        while (!ready.get()) {
            if (cancelled.get()) {
                throw IllegalStateException("Descarga cancelada.")
            }
            if (System.currentTimeMillis() > deadline) {
                throw IllegalStateException("El extractor no está disponible.")
            }
            Thread.sleep(150)
        }
    }

    private fun workRoot(): File =
        context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: context.filesDir

    private fun newWorkDir(): File {
        val root = workRoot()
        return File(root, "job-${System.currentTimeMillis()}").apply { mkdirs() }
    }

    private fun cleanStaleWorkDirs() {
        val active = activeWorkDir.get()
        workRoot().listFiles()?.forEach { dir ->
            if (dir.isDirectory && dir.name.startsWith("job-") && dir != active) {
                dir.deleteRecursively()
            }
        }
    }

    private fun ensureFreeSpace() {
        val stats = StatFs(workRoot().path)
        if (stats.availableBytes < MIN_FREE_BYTES) {
            throw IllegalStateException("No hay suficiente espacio libre en el dispositivo.")
        }
    }

    private fun enforceSizeLimit(files: List<File>) {
        var total = 0L
        for (file in files) {
            total += file.length()
        }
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

    private fun notifyProgress(message: String, percent: Int?) {
        DownloadService.update(context, message, percent)
        val payload = JSObject()
        payload.put("message", message)
        if (percent == null) {
            payload.put("percent", JSObject.NULL)
        } else {
            payload.put("percent", percent)
        }
        notifyListeners("progress", payload)
    }

    private fun cancelProcess() {
        processId.getAndSet(null)?.let { id ->
            runCatching { YoutubeDL.getInstance().destroyProcessById(id) }
        }
    }

    private fun mapError(error: Throwable, url: String = ""): String {
        val text = (error.message ?: error.toString()).lowercase(Locale.US)
        return when {
            text.contains("cancel") -> "Descarga cancelada."
            text.contains("espacio libre") -> "No hay suficiente espacio libre en el dispositivo."
            text.contains("tamaño máximo") || text.contains("max-filesize") ||
                text.contains("larger than") || text.contains("file is larger") ->
                "El archivo supera el tamaño máximo permitido."
            text.contains("extractor") -> "El extractor no está disponible."
            text.contains("requested format is not available") ->
                "No se encontró un formato descargable con audio."
            text.contains("no video formats") || text.contains("there is no video") ->
                if (InstagramPublicMedia.isPhotoPost(url)) {
                    "No pude obtener las fotos de esta publicación."
                } else {
                    "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado."
                }
            text.contains("isn't available to everyone") ||
                text.contains("is not available to everyone") ||
                text.contains("can't be seen by certain audiences") ||
                text.contains("cannot be seen by certain audiences") ||
                text.contains("restricted video") ->
                "Este contenido no es público o no está disponible para cualquiera."
            text.contains("not a bot") ||
                text.contains("javascript runtime") ||
                text.contains("js runtime") ||
                text.contains("no supported javascript") ||
                (text.contains("unable to extract") && text.contains("youtube")) ->
                "YouTube no dejó extraer este video en el teléfono. Prueba de nuevo o usa otro enlace público."
            text.contains("login") || text.contains("private") || text.contains("sign in") ->
                "Este contenido no es público o requiere iniciar sesión."
            text.contains("429") || text.contains("403") || text.contains("captcha") ->
                "La plataforma bloqueó la descarga. Intenta de nuevo más tarde."
            else -> "No se pudo descargar este enlace."
        }
    }

    companion object {
        private const val NOTIFICATION_REQUEST = 4100
        private const val STORAGE_REQUEST = 4103
        private const val MAX_JOB_BYTES = 500L * 1024 * 1024
        private const val MIN_FREE_BYTES = 250L * 1024 * 1024
        private const val MAX_POSTER_CHARS = 60_000
        private const val IMAGE_POSTER_THRESHOLD = 8L * 1024 * 1024
        private const val FORMAT_AUTO =
            "bv*[vcodec~='^(avc|h264)']+ba[acodec~='^(aac|mp4a)']/" +
                "b[ext=mp4][vcodec~='^(avc|h264)'][acodec~='^(aac|mp4a)']/" +
                "bv*[vcodec~='^(avc|h264)']+ba[acodec!=none]/" +
                "b[ext=mp4][acodec!=?none]/" +
                "bv+ba[acodec~='^(aac|mp4a)']/" +
                "bv+ba[acodec!=none]/" +
                "b[acodec!=?none]"
        private val MEDIA_EXT = listOf(
            ".mp4", ".webm", ".mkv", ".mov", ".m4a", ".mp3", ".jpg", ".jpeg", ".png", ".webp", ".gif",
        )
    }
}
