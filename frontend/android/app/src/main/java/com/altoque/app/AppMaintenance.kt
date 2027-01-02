package com.altoque.app

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.atomic.AtomicBoolean

object AppMaintenance {
    private const val UPDATE_NOTIFICATION_ID = 4104
    private const val UPDATE_CHANNEL_ID = "altoque_actualizaciones"
    private const val DAY_MS = 24L * 60 * 60 * 1000
    private const val LATEST_RELEASE_API =
        "https://api.github.com/repos/yoredstorm/altoque/releases/latest"
    private val started = AtomicBoolean(false)

    fun schedule(context: Context) {
        val app = context.applicationContext
        EngineMaintenance.ensureEngine(app)
        if (!started.compareAndSet(false, true)) return
        Thread({
            try {
                Thread.sleep(8000)
            } catch (_: InterruptedException) {
                // Continue with the scheduled maintenance.
            }
            EngineMaintenance.maybeUpdateWeekly(app)
        }, "altoque-engine-update").start()
        Thread({
            try {
                Thread.sleep(5000)
            } catch (_: InterruptedException) {
                // Continue with the update check.
            }
            checkForAppUpdate(app)
        }, "altoque-app-update").start()
    }

    private fun checkForAppUpdate(context: Context) {
        try {
            val prefs = context.getSharedPreferences("altoque_updates", Context.MODE_PRIVATE)
            val now = System.currentTimeMillis()
            val lastCheck = prefs.getLong("last_check", 0L)
            if (lastCheck > 0L && now - lastCheck < DAY_MS) return
            if (!EngineMaintenance.isOnline(context)) return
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
            if (!UpdateChecker.isNewer(tag, currentVersionName(context))) return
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
            if (postUpdateNotification(context, tag, target)) {
                prefs.edit().putString("notified", tag).apply()
            }
        } catch (_: Exception) {
            // Update checks are best-effort and silent.
        }
    }

    private fun currentVersionName(context: Context): String {
        return try {
            val info = context.packageManager.getPackageInfo(context.packageName, 0)
            info.versionName ?: "0"
        } catch (_: Exception) {
            "0"
        }
    }

    private fun postUpdateNotification(context: Context, tag: String, url: String): Boolean {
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
            false
        }
    }
}
