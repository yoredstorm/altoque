package com.altoque.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Handler
import android.os.Looper
import com.farimarwat.commons.UpdateChannel
import com.farimarwat.commons.UpdateStatus
import com.farimarwat.library.YoutubeDL
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.atomic.AtomicBoolean

object EngineMaintenance {
    private val ready = AtomicBoolean(false)
    private val initializing = AtomicBoolean(false)
    private const val KEY_LAST_UPDATE = "last_update"
    private const val WEEK_MS = 7L * 24 * 60 * 60 * 1000

    fun ensureEngine(context: Context) {
        if (ready.get() || !initializing.compareAndSet(false, true)) {
            return
        }
        val app = context.applicationContext
        val start = Runnable {
            try {
                YoutubeDL.getInstance().init(
                    app,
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
            } catch (_: Exception) {
                initializing.set(false)
            }
        }
        if (Looper.myLooper() == Looper.getMainLooper()) {
            start.run()
        } else {
            Handler(Looper.getMainLooper()).post(start)
        }
    }

    fun waitUntilReady(context: Context, isCancelled: () -> Boolean) {
        ensureEngine(context)
        val deadline = System.currentTimeMillis() + 60_000
        while (!ready.get()) {
            if (isCancelled()) {
                throw IllegalStateException("Descarga cancelada.")
            }
            if (System.currentTimeMillis() > deadline) {
                throw IllegalStateException("El extractor no está disponible.")
            }
            Thread.sleep(150)
        }
    }

    fun isOnline(context: Context): Boolean {
        val manager = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
            ?: return true
        val network = manager.activeNetwork ?: return false
        val capabilities = manager.getNetworkCapabilities(network) ?: return false
        return capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    fun maybeUpdateWeekly(context: Context) {
        if (NativeDownloadManager.isBusy()) return
        val prefs = context.getSharedPreferences("altoque_engine", Context.MODE_PRIVATE)
        val now = System.currentTimeMillis()
        val last = prefs.getLong(KEY_LAST_UPDATE, 0L)
        if (last == 0L) {
            prefs.edit().putLong(KEY_LAST_UPDATE, now).apply()
            return
        }
        if (now - last < WEEK_MS || !isOnline(context)) return
        if (updateNow(context)) {
            prefs.edit().putLong(KEY_LAST_UPDATE, now).apply()
        }
    }

    fun updateNow(context: Context): Boolean {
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
}
