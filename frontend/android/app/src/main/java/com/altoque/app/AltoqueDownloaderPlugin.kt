package com.altoque.app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaMetadataRetriever
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.provider.Settings
import android.util.Base64
import android.widget.Toast
import androidx.core.app.ActivityCompat
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.exifinterface.media.ExifInterface
import com.farimarwat.commons.UpdateChannel
import com.farimarwat.commons.UpdateStatus
import com.farimarwat.commons.YoutubeDLRequest
import com.farimarwat.commons.YoutubeDLResponse
import com.farimarwat.library.YoutubeDL
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.SecureRandom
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
    private val relayLock = Any()
    private var relay: RelayServer? = null
    private var lastPublished: List<RelayServer.RelayFile> = emptyList()
    private var ffmpegChecked = false
    private var ffmpegPath: File? = null

    override fun load() {
        ensureEngine()
        OverlayBubble.onTap = { cancelDownload() }
        Thread({ cleanStaleWorkDirs() }, "altoque-cleanup").start()
        emitShare(ShareStore.peek())
        Thread({
            try {
                Thread.sleep(8000)
            } catch (_: InterruptedException) {
                // Continue with the scheduled maintenance.
            }
            maybeUpdateEngineWeekly()
        }, "altoque-engine-update").start()
        Thread({
            try {
                Thread.sleep(5000)
            } catch (_: InterruptedException) {
                // Continue with the update check.
            }
            checkForAppUpdate()
        }, "altoque-app-update").start()
    }

    @PluginMethod
    fun getSharedText(call: PluginCall) {
        val ret = JSObject()
        ret.put("text", ShareStore.take())
        call.resolve(ret)
    }

    @PluginMethod
    fun getLaunchAction(call: PluginCall) {
        val ret = JSObject()
        ret.put("action", LaunchStore.take())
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
        cancelDownload()
        call.resolve()
    }

    @PluginMethod
    fun ensureNotificationPermission(call: PluginCall) {
        requestNotificationPermission()
        val ret = JSObject()
        ret.put("granted", DownloadService.canNotify(context))
        call.resolve(ret)
    }

    @PluginMethod
    fun haptic(call: PluginCall) {
        vibratePattern(call.getString("pattern") ?: "tap")
        call.resolve()
    }

    @PluginMethod
    fun startRelay(call: PluginCall) {
        val files = synchronized(relayLock) { lastPublished }
        if (files.isEmpty()) {
            call.reject("No hay archivos recientes para compartir.")
            return
        }
        synchronized(relayLock) {
            relay?.stop()
            relay = null
            val server = RelayServer(context, files, newToken())
            if (!server.start()) {
                call.reject("No se pudo abrir el servidor local.")
                return
            }
            val address = server.url()
            if (address == null) {
                server.stop()
                call.reject("Conéctate a una red Wi-Fi para compartir por QR.")
                return
            }
            relay = server
            val ret = JSObject()
            ret.put("url", address)
            ret.put("seconds", RelayServer.TTL_SECONDS)
            call.resolve(ret)
        }
    }

    @PluginMethod
    fun stopRelay(call: PluginCall) {
        stopRelayInternal()
        call.resolve()
    }

    @PluginMethod
    fun isBubbleEnabled(call: PluginCall) {
        val ret = JSObject()
        ret.put("enabled", OverlayBubble.isAllowed(context))
        call.resolve(ret)
    }

    @PluginMethod
    fun openOverlaySettings(call: PluginCall) {
        try {
            val intent = Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:${context.packageName}"),
            ).apply { addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) }
            context.startActivity(intent)
            call.resolve()
        } catch (_: Exception) {
            try {
                val fallback = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(fallback)
                call.resolve()
            } catch (_: Exception) {
                call.reject("No se pudo abrir los ajustes de burbuja flotante.")
            }
        }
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
        val mainActivity = getActivity() as? MainActivity
        val autoHide = mainActivity?.canAutoHideOnDownload() == true
        if (!autoHide) {
            requestRuntimePermissions()
        }
        stopRelayInternal()
        DownloadService.start(context, "Preparando descarga…")
        notifyProgress("Detectando contenido…", 4)
        if (autoHide) {
            mainActivity?.let { activity ->
                if (activity.consumeAutoHideOnDownload()) {
                    activity.runOnUiThread {
                        Toast.makeText(context, "Descargando en segundo plano…", Toast.LENGTH_SHORT).show()
                        activity.moveTaskToBack(true)
                    }
                }
            }
        }
        Thread({ runDownload(call, url, mode) }, "altoque-download").start()
    }

    fun emitShare(text: String?) {
        if (text.isNullOrEmpty()) return
        val payload = JSObject()
        payload.put("text", text)
        notifyListeners("share", payload)
    }

    fun emitLaunch(action: String?) {
        if (action.isNullOrEmpty()) return
        val payload = JSObject()
        payload.put("action", action)
        notifyListeners("launch", payload)
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        val activity = getActivity() ?: return
        runCatching {
            ActivityCompat.requestPermissions(
                activity,
                arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                NOTIFICATION_REQUEST,
            )
        }
    }

    private fun requestRuntimePermissions() {
        val activity = getActivity() ?: return
        requestNotificationPermission()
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
        var failureMessage: String? = null
        try {
            if (cancelled.get()) {
                failureMessage = "Descarga cancelada."
                call.reject(failureMessage)
                return
            }
            ensureFreeSpace()
            cleanStaleWorkDirs()
            val workDir = newWorkDir()
            activeWorkDir.set(workDir)
            val usePage = mode != "audio" && mode != "gif" && mode != "frame" &&
                InstagramPublicMedia.isPhotoPost(url)
            if (usePage) {
                notifyProgress("Buscando fotos públicas…", 12)
                var pageFiles = downloadInstagramPage(url, workDir)
                if (cancelled.get()) {
                    failureMessage = "Descarga cancelada."
                    call.reject(failureMessage)
                    return
                }
                if (mode == "photos") {
                    pageFiles = pageFiles.filter { isImageFile(it) }
                }
                if (pageFiles.isNotEmpty() && pageFiles.none { needsAudioFallback(it) }) {
                    pageFiles = renameInstagramFiles(pageFiles, url)
                    enforceSizeLimit(pageFiles)
                    publishAndResolve(call, pageFiles)
                    completed = true
                    return
                }
                workDir.listFiles()?.forEach { it.delete() }
            }
            waitUntilReady()
            if (cancelled.get()) {
                failureMessage = "Descarga cancelada."
                call.reject(failureMessage)
                return
            }
            val request = buildRequest(url, mode, workDir)
            val terminalError = downloadWithRetry(request, workDir)
            if (terminalError != null) {
                if (tryInstagramImageFallback(call, url, mode, workDir, terminalError)) {
                    completed = true
                    return
                }
                failureMessage = mapError(terminalError, url)
                call.reject(failureMessage)
                return
            }
            notifyProgress("Preparando archivo…", 92)
            var files = collectMedia(workDir)
            if (files.isEmpty()) {
                if (tryInstagramImageFallback(call, url, mode, workDir, null)) {
                    completed = true
                    return
                }
                failureMessage = if (InstagramPublicMedia.isPhotoPost(url)) {
                    "No pude obtener las fotos de esta publicación."
                } else {
                    "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado."
                }
                call.reject(failureMessage)
                return
            }
            files = when (mode) {
                "photos" -> {
                    val photos = files.filter { isImageFile(it) }.map { sanitizeDownloadedNames(listOf(it)).first() }
                    if (photos.isEmpty()) {
                        failureMessage = "No se encontraron fotos en esta publicación."
                        call.reject(failureMessage)
                        return
                    }
                    photos
                }
                "frame" -> {
                    val sources = sanitizeDownloadedNames(files)
                    val frames = extractFrames(sources, workDir)
                    if (frames.isEmpty()) {
                        failureMessage = "No se pudo extraer la portada del video."
                        call.reject(failureMessage)
                        return
                    }
                    frames
                }
                "gif" -> {
                    val sources = sanitizeDownloadedNames(files)
                    val gifs = sources.mapNotNull { toGif(it, workDir) }
                    if (gifs.isEmpty()) {
                        failureMessage = "No se pudo crear el GIF."
                        call.reject(failureMessage)
                        return
                    }
                    gifs
                }
                else -> sanitizeDownloadedNames(files)
            }
            enforceSizeLimit(files)
            publishAndResolve(call, files)
            completed = true
        } catch (exc: Exception) {
            failureMessage = mapError(exc, url)
            call.reject(failureMessage)
        } finally {
            processId.set(null)
            activeWorkDir.set(null)
            busy.set(false)
            if (!completed) {
                val message = failureMessage
                val wasCancelled = cancelled.get() ||
                    message == null ||
                    message.contains("cancelada", ignoreCase = true)
                if (wasCancelled) {
                    DownloadService.stop(context)
                } else {
                    DownloadService.fail(context, message!!)
                }
            }
        }
    }

    private fun downloadWithRetry(request: YoutubeDLRequest, workDir: File): Throwable? {
        var networkWaits = 0
        var healTries = 0
        while (true) {
            val error = executeYtDlp(request)
            if (error == null) return null
            if (cancelled.get()) {
                throw IllegalStateException("Descarga cancelada.")
            }
            if (isNetworkFailure(error) && !isOnline() && networkWaits < MAX_NETWORK_WAITS) {
                networkWaits++
                notifyProgress("Sin conexión. Se descargará al volver la señal…", null)
                if (!waitForNetwork(NETWORK_WAIT_TIMEOUT_MS)) {
                    if (cancelled.get()) throw IllegalStateException("Descarga cancelada.")
                    throw IllegalStateException("No hay conexión a internet.")
                }
                continue
            }
            if (healTries < 1 && looksLikeExtractorFailure(error)) {
                healTries++
                notifyProgress("Actualizando motor…", 8)
                if (updateEngineNow()) {
                    enginePrefs().edit().putLong(KEY_LAST_UPDATE, System.currentTimeMillis()).apply()
                    if (cancelled.get()) throw IllegalStateException("Descarga cancelada.")
                    workDir.listFiles()?.forEach { it.delete() }
                    notifyProgress("Reintentando…", 10)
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
                notifyProgress("Descargando…", if (percent >= 0) minOf(percent, 90) else null)
            },
            { id: String -> processId.set(id) },
            { _: YoutubeDLResponse -> done.countDown() },
            { err: Throwable ->
                error.set(err)
                done.countDown()
            },
        )
        if (!done.await(10, TimeUnit.MINUTES)) {
            cancelProcess()
            throw IllegalStateException("La descarga tardó demasiado.")
        }
        if (cancelled.get()) {
            throw IllegalStateException("Descarga cancelada.")
        }
        return error.get()
    }

    private fun tryInstagramImageFallback(
        call: PluginCall,
        url: String,
        mode: String,
        workDir: File,
        error: Throwable?,
    ): Boolean {
        if (mode == "audio" || mode == "gif" || mode == "frame" || mode == "photos") {
            return false
        }
        if (!url.contains("instagram.com", ignoreCase = true)) {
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
            throw IllegalStateException("Descarga cancelada.")
        }
        if (files.isEmpty()) {
            return false
        }
        val renamed = renameInstagramFiles(files, url)
        enforceSizeLimit(renamed)
        publishAndResolve(call, renamed)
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
            val item = JSObject()
            item.put("path", file.absolutePath)
            item.put("webPath", file.absolutePath)
            item.put("filename", published.displayName)
            item.put("mimeType", mime)
            item.put("size", file.length())
            posterFor(file)?.let { poster -> item.put("poster", poster) }
            payload.put(item)
        }
        synchronized(relayLock) { lastPublished = relayFiles }
        val ret = JSObject()
        ret.put("files", payload)
        notifyProgress("Archivo listo.", 100)
        val message = if (allDuplicates && files.isNotEmpty()) {
            "Ya estaba guardado (Al Toque)."
        } else {
            completionMessage(files)
        }
        DownloadService.finish(context, message, uris)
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
            listOf(
                "-i",
                file.absolutePath,
                "-map_metadata",
                "-1",
                "-c",
                "copy",
                temp.absolutePath,
            ),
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
            val builder = ProcessBuilder(listOf(binary.absolutePath, "-y", "-hide_banner", "-loglevel", "error") + args)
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
        request.addOption("--socket-timeout", "20")
        request.addOption("--retries", "2")
        request.addOption("--playlist-end", "20")
        request.addOption("--max-filesize", "500M")
        request.addOption("--output-na-placeholder", "Al Toque")
        when (mode) {
            "audio" -> {
                request.addOption("-x")
                request.addOption("--audio-format", "m4a")
            }
            "compact", "gif", "frame" -> {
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

    private fun cancelDownload() {
        cancelled.set(true)
        DownloadService.update(context, "Cancelando…", null)
        processId.getAndSet(null)?.let { id ->
            runCatching { YoutubeDL.getInstance().destroyProcessById(id) }
        }
    }

    private fun cancelProcess() {
        processId.getAndSet(null)?.let { id ->
            runCatching { YoutubeDL.getInstance().destroyProcessById(id) }
        }
    }

    private fun vibratePattern(pattern: String) {
        val spec = when (pattern) {
            "start" -> HapticSpec(
                longArrayOf(0, 22, 30, 22, 30, 22, 50, 120),
                intArrayOf(0, 190, 0, 190, 0, 230, 0, 255),
            )
            "progress" -> HapticSpec(longArrayOf(0, 26), intArrayOf(0, 210))
            "success" -> HapticSpec(
                longArrayOf(0, 32, 40, 32, 40, 140),
                intArrayOf(0, 200, 0, 215, 0, 255),
            )
            "error" -> HapticSpec(
                longArrayOf(0, 90, 55, 90, 55, 190),
                intArrayOf(0, 255, 0, 230, 0, 255),
            )
            "partial" -> HapticSpec(
                longArrayOf(0, 36, 36, 36, 36, 72),
                intArrayOf(0, 185, 0, 185, 0, 230),
            )
            else -> HapticSpec(longArrayOf(0, 16), intArrayOf(0, 150))
        }
        try {
            val vibrator = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val manager = context.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager
                manager?.defaultVibrator
            } else {
                @Suppress("DEPRECATION")
                context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
            } ?: return
            if (!vibrator.hasVibrator()) return
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val effect = if (vibrator.hasAmplitudeControl()) {
                    VibrationEffect.createWaveform(spec.timings, spec.amplitudes, -1)
                } else {
                    VibrationEffect.createWaveform(spec.timings, -1)
                }
                vibrator.vibrate(effect)
            } else {
                @Suppress("DEPRECATION")
                vibrator.vibrate(spec.timings, -1)
            }
        } catch (_: Exception) {
            // Haptics are optional and can be disabled by the system.
        }
    }

    private fun stopRelayInternal() {
        synchronized(relayLock) {
            relay?.stop()
            relay = null
        }
    }

    private fun newToken(): String {
        val bytes = ByteArray(16)
        SecureRandom().nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }

    private fun enginePrefs() = context.getSharedPreferences("altoque_engine", Context.MODE_PRIVATE)

    private fun updatePrefs() = context.getSharedPreferences("altoque_updates", Context.MODE_PRIVATE)

    private fun maybeUpdateEngineWeekly() {
        if (busy.get()) return
        val prefs = enginePrefs()
        val now = System.currentTimeMillis()
        val last = prefs.getLong(KEY_LAST_UPDATE, 0L)
        if (last == 0L) {
            prefs.edit().putLong(KEY_LAST_UPDATE, now).apply()
            return
        }
        if (now - last < WEEK_MS || !isOnline()) return
        if (updateEngineNow()) {
            prefs.edit().putLong(KEY_LAST_UPDATE, now).apply()
        }
    }

    private fun updateEngineNow(): Boolean {
        return try {
            var status: UpdateStatus? = null
            var failure: Throwable? = null
            runBlocking {
                withTimeoutOrNull(90_000) {
                    YoutubeDL.getInstance().updateYoutubeDL(
                        context.applicationContext,
                        UpdateChannel.STABLE,
                        { value -> status = value },
                        { error -> failure = error },
                    )
                }
            }
            failure == null && status != null
        } catch (_: Exception) {
            false
        }
    }

    private fun checkForAppUpdate() {
        try {
            val prefs = updatePrefs()
            val now = System.currentTimeMillis()
            val lastCheck = prefs.getLong("last_check", 0L)
            if (lastCheck > 0L && now - lastCheck < DAY_MS) return
            if (!isOnline()) return
            val connection = (URL(LATEST_RELEASE_API).openConnection() as HttpURLConnection).apply {
                connectTimeout = 8000
                readTimeout = 8000
                setRequestProperty("User-Agent", "AlToque-App")
                setRequestProperty("Accept", "application/vnd.github+json")
            }
            val code = connection.responseCode
            if (code !in 200..299) {
                connection.disconnect()
                return
            }
            val body = connection.inputStream.bufferedReader().use { it.readText() }
            connection.disconnect()
            val json = JSONObject(body)
            val tag = json.optString("tag_name").trim()
            if (tag.isEmpty()) return
            prefs.edit().putLong("last_check", now).apply()
            if (!UpdateChecker.isNewer(tag, currentVersionName())) return
            if (prefs.getString("notified", "") == tag) return
            var apkUrl: String? = null
            val assets = json.optJSONArray("assets")
            if (assets != null) {
                for (index in 0 until assets.length()) {
                    val asset = assets.optJSONObject(index) ?: continue
                    if (asset.optString("name") == "al-toque-release.apk") {
                        apkUrl = asset.optString("browser_download_url").ifEmpty { null }
                    }
                }
            }
            val target = apkUrl
                ?: json.optString("html_url").ifEmpty { null }
                ?: return
            if (postUpdateNotification(tag, target)) {
                prefs.edit().putString("notified", tag).apply()
            }
        } catch (_: Exception) {
            // Update checks are best-effort and silent.
        }
    }

    private fun currentVersionName(): String {
        return try {
            val info = context.packageManager.getPackageInfo(context.packageName, 0)
            info.versionName ?: "0"
        } catch (_: Exception) {
            "0"
        }
    }

    private fun postUpdateNotification(tag: String, url: String): Boolean {
        if (!DownloadService.canNotify(context)) return false
        val manager = context.getSystemService(NotificationManager::class.java) ?: return false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
            manager.getNotificationChannel(UPDATE_CHANNEL_ID) == null
        ) {
            manager.createNotificationChannel(
                NotificationChannel(
                    UPDATE_CHANNEL_ID,
                    "Actualizaciones",
                    NotificationManager.IMPORTANCE_LOW,
                ).apply {
                    description = "Avisos de nuevas versiones de Al Toque"
                    setShowBadge(false)
                },
            )
        }
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        val pending = PendingIntent.getActivity(
            context,
            2,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = NotificationCompat.Builder(context, UPDATE_CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_download)
            .setContentTitle("Nueva versión de Al Toque")
            .setContentText("Toca para descargar Al Toque ${tag.removePrefix("v")}.")
            .setAutoCancel(true)
            .setContentIntent(pending)
            .build()
        return try {
            NotificationManagerCompat.from(context).notify(UPDATE_NOTIFICATION_ID, notification)
            true
        } catch (_: SecurityException) {
            // Notification permission may have been revoked.
            false
        }
    }

    private fun isOnline(): Boolean {
        val manager = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
            ?: return true
        val network = manager.activeNetwork ?: return false
        val capabilities = manager.getNetworkCapabilities(network) ?: return false
        return capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private fun waitForNetwork(maxMs: Long): Boolean {
        val deadline = System.currentTimeMillis() + maxMs
        while (System.currentTimeMillis() < deadline) {
            if (cancelled.get()) return false
            if (isOnline()) return true
            try {
                Thread.sleep(500)
            } catch (_: InterruptedException) {
                return false
            }
        }
        return isOnline()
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
        return when {
            text.contains("cancel") -> "Descarga cancelada."
            text.contains("espacio libre") -> "No hay suficiente espacio libre en el dispositivo."
            text.contains("tamaño máximo") || text.contains("max-filesize") ||
                text.contains("larger than") || text.contains("file is larger") ->
                "El archivo supera el tamaño máximo permitido."
            text.contains("no hay conexión") -> "No hay conexión a internet."
            text.contains("tardó demasiado") || text.contains("tardo demasiado") ->
                "La descarga tardó demasiado."
            text.contains("no se encontraron fotos") -> "No se encontraron fotos en esta publicación."
            text.contains("portada") -> "No se pudo extraer la portada del video."
            text.contains("gif") -> "No se pudo crear el GIF."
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

    private data class HapticSpec(val timings: LongArray, val amplitudes: IntArray)

    companion object {
        private const val NOTIFICATION_REQUEST = 4100
        private const val STORAGE_REQUEST = 4103
        private const val UPDATE_NOTIFICATION_ID = 4104
        private const val UPDATE_CHANNEL_ID = "altoque_actualizaciones"
        private const val KEY_LAST_UPDATE = "last_update"
        private const val WEEK_MS = 7L * 24 * 60 * 60 * 1000
        private const val DAY_MS = 24L * 60 * 60 * 1000
        private const val MAX_NETWORK_WAITS = 3
        private const val NETWORK_WAIT_TIMEOUT_MS = 10L * 60 * 1000
        private const val MAX_JOB_BYTES = 500L * 1024 * 1024
        private const val MIN_FREE_BYTES = 250L * 1024 * 1024
        private const val MAX_POSTER_CHARS = 60_000
        private const val IMAGE_POSTER_THRESHOLD = 8L * 1024 * 1024
        private const val LATEST_RELEASE_API =
            "https://api.github.com/repos/yoredstorm/altoque/releases/latest"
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
