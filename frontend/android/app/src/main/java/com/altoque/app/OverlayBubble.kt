package com.altoque.app

import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView

object OverlayBubble {
    private val handler = Handler(Looper.getMainLooper())
    private var appContext: Context? = null
    private var container: LinearLayout? = null
    private var labelView: TextView? = null
    private var progressView: ProgressBar? = null
    private var attached = false
    @Volatile var onTap: (() -> Unit)? = null

    fun isAllowed(context: Context): Boolean = Settings.canDrawOverlays(context)

    fun show(context: Context, message: String, percent: Int?) {
        if (!isAllowed(context)) return
        val app = context.applicationContext
        appContext = app
        handler.post {
            try {
                ensureView(app)
                labelView?.text = if (percent == null) message else "$message · $percent%"
                progressView?.apply {
                    isIndeterminate = percent == null
                    if (percent != null) progress = percent.coerceIn(0, 100)
                }
                if (!attached) {
                    val wm = app.getSystemService(Context.WINDOW_SERVICE) as WindowManager
                    wm.addView(container, layoutParams(app))
                    attached = true
                }
            } catch (_: Exception) {
                // The overlay is optional; never interrupt the download for it.
            }
        }
    }

    fun hide() {
        handler.post {
            val app = appContext ?: return@post
            if (!attached) return@post
            try {
                val wm = app.getSystemService(Context.WINDOW_SERVICE) as WindowManager
                container?.let { wm.removeView(it) }
            } catch (_: Exception) {
                // View was already detached.
            }
            attached = false
        }
    }

    private fun ensureView(context: Context) {
        if (container != null) return
        val root = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(context, 14), dp(context, 8), dp(context, 14), dp(context, 10))
            background = GradientDrawable().apply {
                cornerRadius = dp(context, 22).toFloat()
                setColor(Color.parseColor("#F01C1916"))
                setStroke(dp(context, 1), Color.parseColor("#4A4039"))
            }
            setOnClickListener { onTap?.invoke() }
        }
        val text = TextView(context).apply {
            setTextColor(Color.parseColor("#F5F1EA"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            maxLines = 1
            ellipsize = android.text.TextUtils.TruncateAt.END
            maxWidth = dp(context, 190)
        }
        val bar = ProgressBar(context, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 100
            layoutParams = LinearLayout.LayoutParams(dp(context, 130), dp(context, 4)).apply {
                topMargin = dp(context, 6)
            }
        }
        root.addView(text)
        root.addView(bar)
        container = root
        labelView = text
        progressView = bar
    }

    private fun layoutParams(context: Context): WindowManager.LayoutParams {
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }
        return WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.END
            x = dp(context, 12)
            y = dp(context, 96)
        }
    }

    private fun dp(context: Context, value: Int): Int =
        (value * context.resources.displayMetrics.density).toInt()
}
