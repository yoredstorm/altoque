package com.altoque.app

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat

class DownloadService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        ensureChannel(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
        } else {
            0
        }
        ServiceCompat.startForeground(this, PROGRESS_ID, buildProgress(this), type)
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    companion object {
        private const val CHANNEL_ID = "altoque_descargas"
        private const val RESULT_CHANNEL_ID = "altoque_resultados"
        private const val PROGRESS_ID = 4101
        private const val DONE_ID = 4102
        private const val FAIL_ID = 4105

        @Volatile private var message = "Preparando descarga…"
        @Volatile private var percent: Int? = null
        @Volatile private var running = false

        val isRunning: Boolean
            get() = running

        @Synchronized
        fun start(context: Context, initialMessage: String): Boolean {
            val app = context.applicationContext
            if (running) {
                update(app, initialMessage, null)
                return true
            }
            message = initialMessage
            percent = null
            running = true
            ensureChannel(app)
            cancelSafely(app, DONE_ID)
            cancelSafely(app, FAIL_ID)
            return try {
                ContextCompat.startForegroundService(app, Intent(app, DownloadService::class.java))
                true
            } catch (_: Exception) {
                // If the system refuses the foreground service, leave the job queued.
                running = false
                false
            }
        }

        fun update(context: Context, nextMessage: String, nextPercent: Int?) {
            message = nextMessage
            percent = nextPercent
            if (!running) return
            notifySafely(context, PROGRESS_ID, buildProgress(context))
            OverlayBubble.show(context, nextMessage, nextPercent)
        }

        fun postResult(context: Context, successMessage: String?, uris: List<Uri>) {
            val app = context.applicationContext
            val message = successMessage ?: "Archivo guardado."
            ensureChannel(app)
            OverlayBubble.complete(app, message, true)
            notifySafely(app, DONE_ID, buildDone(app, message, uris))
        }

        fun postFailure(context: Context, failureMessage: String) {
            val app = context.applicationContext
            val message = failureMessage.ifBlank { "No se pudo descargar este enlace." }
            ensureChannel(app)
            OverlayBubble.complete(app, message, false)
            notifySafely(app, FAIL_ID, buildFailure(app, message))
        }

        fun stop(context: Context, hideBubble: Boolean = true) {
            val app = context.applicationContext
            running = false
            if (hideBubble) OverlayBubble.hide()
            app.stopService(Intent(app, DownloadService::class.java))
            cancelSafely(app, PROGRESS_ID)
        }

        private fun ensureChannel(context: Context) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
            val manager = context.getSystemService(NotificationManager::class.java) ?: return
            if (manager.getNotificationChannel(CHANNEL_ID) == null) {
                val progress = NotificationChannel(
                    CHANNEL_ID,
                    "Descargas",
                    NotificationManager.IMPORTANCE_LOW,
                ).apply {
                    description = "Progreso de las descargas de Al Toque"
                    setShowBadge(false)
                }
                manager.createNotificationChannel(progress)
            }
            if (manager.getNotificationChannel(RESULT_CHANNEL_ID) == null) {
                val results = NotificationChannel(
                    RESULT_CHANNEL_ID,
                    "Resultados",
                    NotificationManager.IMPORTANCE_DEFAULT,
                ).apply {
                    description = "Avisos al terminar o fallar una descarga"
                    setShowBadge(false)
                }
                manager.createNotificationChannel(results)
            }
        }

        private fun buildProgress(context: Context): Notification {
            val p = percent
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.BAKLAVA) {
                return buildLiveProgress(context, p)
            }
            val builder = NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_download)
                .setContentTitle("Al Toque")
                .setContentText(message)
                .setOnlyAlertOnce(true)
                .setOngoing(true)
                .setSilent(true)
                .setCategory(NotificationCompat.CATEGORY_PROGRESS)
                .setPriority(NotificationCompat.PRIORITY_LOW)
                .setContentIntent(openApp(context))
            if (p == null) {
                builder.setProgress(0, 0, true)
            } else {
                builder.setProgress(100, p.coerceIn(0, 100), false)
            }
            return builder.build()
        }

        @androidx.annotation.RequiresApi(Build.VERSION_CODES.BAKLAVA)
        private fun buildLiveProgress(context: Context, p: Int?): Notification {
            val clamped = p?.coerceIn(0, 100)
            val style = Notification.ProgressStyle()
                .setProgress(clamped ?: 0)
                .setProgressIndeterminate(clamped == null)
                .setStyledByProgress(true)
                .addProgressSegment(
                    Notification.ProgressStyle.Segment(100).setColor(0xFFFF3D6E.toInt()),
                )
            val builder = Notification.Builder(context, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_download)
                .setContentTitle("Al Toque")
                .setContentText(message)
                .setOnlyAlertOnce(true)
                .setOngoing(true)
                .setCategory(Notification.CATEGORY_PROGRESS)
                .setContentIntent(openApp(context))
                .setColor(0xFFFF3D6E.toInt())
                .setShortCriticalText(if (clamped == null) "Al Toque" else "$clamped%")
                .setStyle(style)
            val manager = context.getSystemService(NotificationManager::class.java)
            if (manager?.canPostPromotedNotifications() == true) {
                builder.setFlag(Notification.FLAG_PROMOTED_ONGOING, true)
            }
            return builder.build()
        }

        private fun buildDone(context: Context, text: String, uris: List<Uri>): Notification {
            val builder = NotificationCompat.Builder(context, RESULT_CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_download)
                .setContentTitle("Al Toque · descarga lista")
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setAutoCancel(true)
                .setCategory(NotificationCompat.CATEGORY_STATUS)
                .setPriority(NotificationCompat.PRIORITY_DEFAULT)
                .setContentIntent(openApp(context))
            shareIntent(context, uris)?.let { pending ->
                builder.addAction(android.R.drawable.ic_menu_share, "Compartir", pending)
            }
            return builder.build()
        }

        private fun buildFailure(context: Context, text: String): Notification {
            return NotificationCompat.Builder(context, RESULT_CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_download)
                .setContentTitle("Al Toque · no se pudo descargar")
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setAutoCancel(true)
                .setCategory(NotificationCompat.CATEGORY_ERROR)
                .setPriority(NotificationCompat.PRIORITY_DEFAULT)
                .setContentIntent(openApp(context))
                .build()
        }

        private fun openApp(context: Context): PendingIntent {
            val intent = Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            return PendingIntent.getActivity(
                context,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        }

        private fun shareIntent(context: Context, uris: List<Uri>): PendingIntent? {
            if (uris.isEmpty()) return null
            val send = if (uris.size == 1) {
                Intent(Intent.ACTION_SEND).apply {
                    type = context.contentResolver.getType(uris[0]) ?: "*/*"
                    putExtra(Intent.EXTRA_STREAM, uris[0])
                }
            } else {
                Intent(Intent.ACTION_SEND_MULTIPLE).apply {
                    type = "*/*"
                    putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(uris))
                }
            }
            send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            send.clipData = ClipData.newUri(context.contentResolver, "Al Toque", uris[0]).apply {
                for (index in 1 until uris.size) {
                    addItem(ClipData.Item(uris[index]))
                }
            }
            val chooser = Intent.createChooser(send, "Compartir").apply {
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            return PendingIntent.getActivity(
                context,
                1,
                chooser,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        }

        fun canNotify(context: Context): Boolean =
            Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
                PackageManager.PERMISSION_GRANTED

        private fun notifySafely(context: Context, id: Int, notification: Notification) {
            if (!canNotify(context)) return
            try {
                NotificationManagerCompat.from(context).notify(id, notification)
            } catch (_: SecurityException) {
                // Notification permission can be revoked while the app is running.
            }
        }

        private fun cancelSafely(context: Context, id: Int) {
            try {
                NotificationManagerCompat.from(context).cancel(id)
            } catch (_: SecurityException) {
                // Nothing to cancel when notifications are disabled.
            }
        }
    }
}
