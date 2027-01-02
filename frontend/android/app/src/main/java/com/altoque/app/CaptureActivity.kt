package com.altoque.app

import android.app.Activity
import android.content.ClipboardManager
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.widget.Toast

class CaptureActivity : Activity() {
    private val handler = Handler(Looper.getMainLooper())
    private var handled = false
    private var pastePending = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (savedInstanceState != null) {
            finish()
            return
        }
        val action = intent.getStringExtra(EXTRA_ACTION)
        if (action == ACTION_PASTE) {
            pastePending = true
        } else {
            val text = MainActivity.extractSharedText(intent)
            if (text.isNullOrEmpty()) {
                finish()
                return
            }
            handleText(text, "share")
        }
    }

    override fun onResume() {
        super.onResume()
        if (pastePending && !handled) {
            handler.postDelayed({
                if (handled) return@postDelayed
                val text = readClipboard()
                if (text.isNullOrEmpty()) {
                    handled = true
                    showToast("No hay un enlace en el portapapeles.")
                    finish()
                } else {
                    handleText(text, "paste")
                }
            }, 140)
        }
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        super.onDestroy()
    }

    private fun readClipboard(): String? {
        return try {
            val clipboard = getSystemService(ClipboardManager::class.java) ?: return null
            val clip = clipboard.primaryClip ?: return null
            if (clip.itemCount <= 0) return null
            clip.getItemAt(0).coerceToText(this)?.toString()
        } catch (_: Exception) {
            null
        }
    }

    private fun handleText(text: String, origin: String) {
        if (handled) return
        handled = true
        val app = applicationContext
        Thread({
            val result = LinkIntake.accept(app, text, origin)
            runOnUiThread {
                if (result.count > 0) {
                    if (!DownloadService.isRunning) {
                        NativeDownloadManager.prependPrepareForeground(app)
                    }
                    NativeDownloadManager.resumePending(app)
                    showToast("Descargando en segundo plano…")
                } else {
                    showToast(result.error ?: "No se pudo leer el enlace.")
                }
                finish()
            }
        }, "altoque-capture").start()
    }

    private fun showToast(message: String) {
        handler.post {
            Toast.makeText(applicationContext, message, Toast.LENGTH_LONG).show()
        }
    }

    companion object {
        const val EXTRA_ACTION = "altoque_capture_action"
        const val ACTION_PASTE = "paste"
    }
}
