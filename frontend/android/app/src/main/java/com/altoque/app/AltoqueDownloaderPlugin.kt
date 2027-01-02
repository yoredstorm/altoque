package com.altoque.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import java.security.SecureRandom

@CapacitorPlugin(name = "AltoqueDownloader")
class AltoqueDownloaderPlugin : Plugin() {
    private val relayLock = Any()
    private var relay: RelayServer? = null

    override fun load() {
        NativeDownloadManager.resumePending(context)
        emitShare(ShareStore.peek())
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
            NativeDownloadManager.cleanupWorkDirs(context)
            call.resolve()
        }, "altoque-cleanup").start()
    }

    @PluginMethod
    fun cancel(call: PluginCall) {
        NativeDownloadManager.cancelUiJobs()
        call.resolve()
    }

    @PluginMethod
    fun resolveUrl(call: PluginCall) {
        val raw = call.getString("url").orEmpty().trim()
        val resolved = LinkResolver.resolve(raw)
        val parsed = PublicationUrl.parse(resolved)
        val url = parsed.url
        if (url != null) {
            val ret = JSObject()
            ret.put("url", url)
            call.resolve(ret)
        } else {
            call.reject(parsed.error ?: "Pega un enlace válido.")
        }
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
        Haptics.vibrate(context, call.getString("pattern") ?: "tap")
        call.resolve()
    }

    @PluginMethod
    fun startRelay(call: PluginCall) {
        NativeDownloadManager.ensureInit(context)
        val files = NativeDownloadManager.lastPublished()
        synchronized(relayLock) {
            relay?.stop()
            relay = null
            val server = RelayServer(context, files, newToken()) { text ->
                val result = LinkIntake.accept(context, text, "relay")
                if (result.count > 0) null else result.error ?: "No se pudo agregar el enlace."
            }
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
        synchronized(relayLock) {
            relay?.stop()
            relay = null
        }
        call.resolve()
    }

    @PluginMethod
    fun isBubbleEnabled(call: PluginCall) {
        val ret = JSObject()
        ret.put("enabled", OverlayBubble.isAllowed(context))
        call.resolve(ret)
    }

    @PluginMethod
    fun openLiveUpdatesSettings(call: PluginCall) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.BAKLAVA) {
            call.reject("Live Updates requiere Android 16 o superior.")
            return
        }
        try {
            val intent = Intent(Settings.ACTION_APP_NOTIFICATION_PROMOTION_SETTINGS).apply {
                putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
            call.resolve()
        } catch (_: Exception) {
            call.reject("No se pudo abrir los ajustes de Live Updates.")
        }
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
        val rawUrl = call.getString("url").orEmpty().trim()
        val parsed = PublicationUrl.parse(rawUrl)
        val url = parsed.url
        if (url == null) {
            call.reject(parsed.error ?: "Pega un enlace válido.")
            return
        }
        val mode = call.getString("mode") ?: "auto"
        requestRuntimePermissions()
        val callbacks = NativeDownloadManager.UiCallbacks(
            onProgress = { message, percent -> emitProgress(message, percent) },
            onSuccess = { result -> call.resolve(resultToJs(result)) },
            onError = { message -> call.reject(message) },
        )
        val job = NativeDownloadManager.enqueue(context, url, mode, "ui", callbacks)
        if (job == null) {
            call.reject("La cola está llena. Espera a que termine una descarga.")
        }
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

    private fun emitProgress(message: String, percent: Int?) {
        val payload = JSObject()
        payload.put("message", message)
        if (percent == null) {
            payload.put("percent", JSObject.NULL)
        } else {
            payload.put("percent", percent)
        }
        notifyListeners("progress", payload)
    }

    private fun resultToJs(result: NativeDownloadManager.JobResult): JSObject {
        val payload = JSArray()
        for (file in result.files) {
            val item = JSObject()
            item.put("path", file.path)
            item.put("webPath", file.webPath)
            item.put("filename", file.filename)
            item.put("mimeType", file.mimeType)
            item.put("size", file.size)
            file.poster?.let { poster -> item.put("poster", poster) }
            payload.put(item)
        }
        val ret = JSObject()
        ret.put("files", payload)
        return ret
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

    private fun newToken(): String {
        val bytes = ByteArray(16)
        SecureRandom().nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }

    companion object {
        private const val NOTIFICATION_REQUEST = 4100
        private const val STORAGE_REQUEST = 4103
    }
}
