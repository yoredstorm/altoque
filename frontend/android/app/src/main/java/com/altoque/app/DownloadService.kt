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
        OverlayBubble.hide()
        super.onDestroy()
    }

    companion object {
        private const val CHANNEL_ID = "altoque_descargas"
        private const val PROGRESS_ID = 4101
        private const val DONE_ID = 4102

        @Volatile private var message = "Preparando descarga…"
        @Volatile private var percent: Int? = null
        @Volatile private var running = false

        fun start(context: Context, initialMessage: String) {
            message = initialMessage
            percent = null
            running = true
            ensureChannel(context)
            try {
                ContextCompat.startForegroundService(context, Intent(context, DownloadService::class.java))
            } catch (_: Exception) {
                // If the system refuses the foreground service, the download still runs while visible.
                running = false
            }
        }

        fun update(context: Context, nextMessage: String, nextPercent: Int?) {
            message = nextMessage
            percent = nextPercent
            if (!running) return
            notifySafely(context, PROGRESS_ID, buildProgress(context))
            OverlayBubble.show(context, nextMessage, nextPercent)
        }

        fun stop(context: Context) {
            running = false
            OverlayBubble.hide()
            context.stopService(Intent(context, DownloadService::class.java))
            cancelSafely(context, PROGRESS_ID)
        }

        fun finish(context: Context, successMessage: String?, uris: List<Uri>) {
            running = false
            OverlayBubble.hide()
            context.stopService(Intent(context, DownloadService::class.java))
            cancelSafely(context, PROGRESS_ID)
            if (successMessage != null) {
                notifySafely(context, DONE_ID, buildDone(context, successMessage, uris))
            }
        }

        private fun ensureChannel(context: Context) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
            val manager = context.getSystemService(NotificationManager::class.java) ?: return
            if (manager.getNotificationChannel(CHANNEL_ID) != null) return
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Descargas",
                NotificationManager.IMPORTANCE_LOW,
            ).apply {
                description = "Progreso de las descargas de Al Toque"
                setShowBadge(false)
            }
            manager.createNotificationChannel(channel)
        }

        private fun buildProgress(context: Context): Notification {
            val p = percent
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

        private fun buildDone(context: Context, text: String, uris: List<Uri>): Notification {
            val builder = NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_download)
                .setContentTitle("Al Toque")
                .setContentText(text)
                .setAutoCancel(true)
                .setCategory(NotificationCompat.CATEGORY_STATUS)
                .setPriority(NotificationCompat.PRIORITY_DEFAULT)
                .setContentIntent(openApp(context))
            shareIntent(context, uris)?.let { pending ->
                builder.addAction(android.R.drawable.ic_menu_share, "Compartir", pending)
            }
            return builder.build()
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
