package com.altoque.app

import android.animation.ValueAnimator
import android.content.Context
import android.content.Intent
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Outline
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.text.TextPaint
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewOutlineProvider
import android.view.WindowManager
import android.view.animation.AccelerateInterpolator
import android.view.animation.DecelerateInterpolator
import android.view.animation.OvershootInterpolator

private const val BG_START = 0xFF261C20.toInt()
private const val BG_END = 0xFF12100E.toInt()
private const val TRACK_COLOR = 0xFF3A2B30.toInt()
private const val BUBBLE_ACCENT = 0xFFFF3D6E.toInt()
private const val BUBBLE_SUCCESS = 0xFF4ADE80.toInt()
private const val BUBBLE_DANGER = 0xFFFB7185.toInt()
private const val BUBBLE_TEXT = 0xFFF5F1EA.toInt()
private const val BUBBLE_MUTED = 0xFFB0AAA3.toInt()
private const val RESULT_MS = 2800L
private const val MODE_PROGRESS = 0
private const val MODE_RESULT = 1

private fun withAlpha(color: Int, alpha: Int): Int = (color and 0x00FFFFFF) or (alpha shl 24)

private fun openApp(context: Context) {
    try {
        val intent = Intent(context, MainActivity::class.java).apply {
            action = Intent.ACTION_MAIN
            addCategory(Intent.CATEGORY_LAUNCHER)
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                Intent.FLAG_ACTIVITY_CLEAR_TOP or
                Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        context.startActivity(intent)
    } catch (_: Exception) {
        // Opening the app is best-effort.
    }
}

object OverlayBubble {
    private val handler = Handler(Looper.getMainLooper())
    private var appContext: Context? = null
    private var capsule: CapsuleView? = null
    private var attached = false
    private var animatingOut = false
    private var hideRunnable: Runnable? = null
    @Volatile var onTap: (() -> Unit)? = null

    fun isAllowed(context: Context): Boolean = Settings.canDrawOverlays(context)

    fun show(context: Context, message: String, percent: Int?) {
        if (!isAllowed(context)) return
        val app = context.applicationContext
        appContext = app
        handler.post {
            try {
                cancelScheduledHide()
                val view = ensureView(app)
                val wasResult = view.isResultMode
                view.setProgressState(message, percent)
                if (ensureAttached(app, view)) {
                    animateIn(view)
                } else {
                    cancelOut(view)
                    if (wasResult) pulse(view)
                }
            } catch (_: Exception) {
                // The overlay is optional; never interrupt the download for it.
            }
        }
    }

    fun complete(context: Context, message: String, ok: Boolean) {
        if (!isAllowed(context)) {
            hide()
            return
        }
        val app = context.applicationContext
        appContext = app
        handler.post {
            try {
                cancelScheduledHide()
                val view = ensureView(app)
                view.setResultState(message, ok)
                if (ensureAttached(app, view)) {
                    animateIn(view)
                } else {
                    cancelOut(view)
                    pulse(view)
                }
                val hide = Runnable { animateOut() }
                hideRunnable = hide
                handler.postDelayed(hide, RESULT_MS)
            } catch (_: Exception) {
                detachNow()
            }
        }
    }

    fun hide() {
        handler.post {
            cancelScheduledHide()
            animateOut()
        }
    }

    private fun ensureView(app: Context): CapsuleView {
        return capsule ?: CapsuleView(app).also {
            it.onProgressTap = { onTap?.invoke() }
            capsule = it
        }
    }

    private fun ensureAttached(app: Context, view: CapsuleView): Boolean {
        if (attached) return false
        view.animate().cancel()
        view.alpha = 1f
        view.scaleX = 1f
        view.scaleY = 1f
        view.translationY = 0f
        val wm = app.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        wm.addView(view, layoutParams(app))
        attached = true
        animatingOut = false
        return true
    }

    private fun animateIn(view: CapsuleView) {
        val app = appContext ?: return
        view.animate().cancel()
        view.scaleX = 0.32f
        view.scaleY = 0.56f
        view.alpha = 0f
        view.translationY = -dp(app, 18f).toFloat()
        view.animate()
            .scaleX(1f)
            .scaleY(1f)
            .alpha(1f)
            .translationY(0f)
            .setDuration(360L)
            .setInterpolator(OvershootInterpolator(1.1f))
            .start()
    }

    private fun pulse(view: CapsuleView) {
        view.animate().cancel()
        view.alpha = 1f
        view.scaleX = 1f
        view.scaleY = 1f
        view.translationY = 0f
        view.animate()
            .scaleX(1.06f)
            .scaleY(1.06f)
            .setDuration(130L)
            .setInterpolator(DecelerateInterpolator())
            .withEndAction {
                view.animate()
                    .scaleX(1f)
                    .scaleY(1f)
                    .setDuration(260L)
                    .setInterpolator(OvershootInterpolator(1.2f))
                    .start()
            }
            .start()
    }

    private fun cancelOut(view: CapsuleView) {
        if (!animatingOut) return
        view.animate().cancel()
        view.alpha = 1f
        view.scaleX = 1f
        view.scaleY = 1f
        view.translationY = 0f
        animatingOut = false
    }

    private fun animateOut() {
        cancelScheduledHide()
        val app = appContext
        val view = capsule
        if (!attached || app == null || view == null) {
            detachNow()
            return
        }
        view.animate().cancel()
        animatingOut = true
        view.animate()
            .scaleX(0.34f)
            .scaleY(0.58f)
            .alpha(0f)
            .translationY(-dp(app, 16f).toFloat())
            .setDuration(220L)
            .setInterpolator(AccelerateInterpolator())
            .withEndAction {
                if (animatingOut) {
                    detachNow()
                }
            }
            .start()
    }

    private fun detachNow() {
        val app = appContext
        val view = capsule
        if (attached && app != null && view != null) {
            try {
                val wm = app.getSystemService(Context.WINDOW_SERVICE) as WindowManager
                wm.removeView(view)
            } catch (_: Exception) {
                // View was already detached.
            }
        }
        attached = false
        animatingOut = false
        if (view != null) {
            view.animate().cancel()
            view.alpha = 1f
            view.scaleX = 1f
            view.scaleY = 1f
            view.translationY = 0f
        }
    }

    private fun cancelScheduledHide() {
        hideRunnable?.let { handler.removeCallbacks(it) }
        hideRunnable = null
    }

    private fun layoutParams(context: Context): WindowManager.LayoutParams {
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }
        return WindowManager.LayoutParams(
            dp(context, 272f),
            dp(context, 84f),
            type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
            x = 0
            y = statusBarHeight(context) + dp(context, 10f)
        }
    }

    private fun statusBarHeight(context: Context): Int {
        val id = context.resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (id > 0) {
            context.resources.getDimensionPixelSize(id)
        } else {
            dp(context, 24f)
        }
    }

    private fun dp(context: Context, value: Float): Int =
        (value * context.resources.displayMetrics.density).toInt()

    private class CapsuleView(context: Context) : View(context) {
        var onProgressTap: (() -> Unit)? = null
        val isResultMode: Boolean
            get() = mode == MODE_RESULT

        private val density = resources.displayMetrics.density
        private val backgroundPaint = Paint(Paint.ANTI_ALIAS_FLAG)
        private val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeWidth = dp(1.2f)
        }
        private val circleFillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
        }
        private val circleStrokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeWidth = dp(1.4f)
        }
        private val iconPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeWidth = dp(2.2f)
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
        }
        private val dotPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
        }
        private val trackPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = TRACK_COLOR
        }
        private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
        }
        private val titlePaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
            textSize = dp(9.5f)
            typeface = Typeface.create("sans-serif", Typeface.BOLD)
            letterSpacing = 0.14f
        }
        private val messagePaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
            color = BUBBLE_TEXT
            textSize = dp(13.5f)
            typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        }
        private val hintPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
            color = BUBBLE_MUTED
            textSize = dp(9.5f)
            typeface = Typeface.create("sans-serif", Typeface.NORMAL)
        }
        private val percentPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
            textAlign = Paint.Align.RIGHT
            textSize = dp(17f)
            typeface = Typeface.create("sans-serif", Typeface.BOLD)
        }
        private val backgroundRect = RectF()
        private val borderRect = RectF()
        private var message = "Preparando descarga…"
        private var mode = MODE_PROGRESS
        private var accent = BUBBLE_ACCENT
        private var targetPercent: Int? = null
        private var shownProgress = 0f
        private var resultOk = true
        private var animator: ValueAnimator? = null

        init {
            elevation = dp(10f)
            outlineProvider = object : ViewOutlineProvider() {
                override fun getOutline(view: View, outline: Outline) {
                    outline.setRoundRect(0, 0, view.width, view.height, view.height / 2f)
                }
            }
            setOnClickListener {
                if (mode == MODE_RESULT) {
                    openApp(context)
                    OverlayBubble.hide()
                } else {
                    onProgressTap?.invoke()
                }
            }
        }

        fun setProgressState(nextMessage: String, percent: Int?) {
            mode = MODE_PROGRESS
            message = nextMessage.ifBlank { "Descargando…" }
            accent = BUBBLE_ACCENT
            resultOk = true
            applyAccent()
            val target = percent?.coerceIn(0, 100)
            targetPercent = target
            if (target == null) {
                animator?.cancel()
                animator = null
                postInvalidateOnAnimation()
            } else {
                animateTo(target.toFloat())
            }
        }

        fun setResultState(nextMessage: String, ok: Boolean) {
            mode = MODE_RESULT
            message = nextMessage.ifBlank { if (ok) "Archivo guardado." else "No se pudo descargar." }
            resultOk = ok
            accent = if (ok) BUBBLE_SUCCESS else BUBBLE_DANGER
            applyAccent()
            animator?.cancel()
            animator = null
            targetPercent = 100
            shownProgress = 100f
            postInvalidateOnAnimation()
        }

        private fun applyAccent() {
            borderPaint.color = withAlpha(accent, 110)
            circleFillPaint.color = withAlpha(accent, 46)
            circleStrokePaint.color = withAlpha(accent, 150)
            iconPaint.color = accent
            dotPaint.color = accent
            fillPaint.color = accent
            titlePaint.color = accent
            percentPaint.color = accent
        }

        private fun animateTo(target: Float) {
            animator?.cancel()
            if (!isAttachedToWindow) {
                shownProgress = target
                invalidate()
                return
            }
            animator = ValueAnimator.ofFloat(shownProgress, target).apply {
                duration = 220L
                interpolator = DecelerateInterpolator()
                addUpdateListener { animation ->
                    shownProgress = animation.animatedValue as Float
                    invalidate()
                }
                start()
            }
        }

        override fun onDetachedFromWindow() {
            animator?.cancel()
            animator = null
            super.onDetachedFromWindow()
        }

        override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
            super.onSizeChanged(w, h, oldw, oldh)
            invalidateOutline()
        }

        override fun onDraw(canvas: Canvas) {
            val w = width.toFloat()
            val h = height.toFloat()
            if (w <= 0f || h <= 0f) return
            val radiusPx = h / 2f
            backgroundRect.set(0f, 0f, w, h)
            backgroundPaint.shader = LinearGradient(
                0f,
                0f,
                w,
                h,
                BG_START,
                BG_END,
                Shader.TileMode.CLAMP,
            )
            canvas.drawRoundRect(backgroundRect, radiusPx, radiusPx, backgroundPaint)
            val inset = borderPaint.strokeWidth / 2f
            borderRect.set(inset, inset, w - inset, h - inset)
            canvas.drawRoundRect(borderRect, radiusPx - inset, radiusPx - inset, borderPaint)

            drawStatusIcon(canvas)

            val textX = dp(62f)
            canvas.drawText("AL TOQUE", textX, dp(26f), titlePaint)
            val percent = percentText()
            val rightReserve = if (percent.isEmpty()) dp(16f) else dp(66f)
            val available = (w - textX - rightReserve).coerceAtLeast(dp(50f))
            val shown = TextUtils.ellipsize(message, messagePaint, available, TextUtils.TruncateAt.END)
            canvas.drawText(shown.toString(), textX, dp(46f), messagePaint)
            val hint = when {
                mode == MODE_RESULT && resultOk -> "Toca para abrir Al Toque"
                mode == MODE_RESULT -> "Toca para volver a Al Toque"
                else -> "Toca para cancelar"
            }
            canvas.drawText(hint, textX, dp(61f), hintPaint)
            if (percent.isNotEmpty()) {
                canvas.drawText(percent, w - dp(16f), dp(42f), percentPaint)
            }

            drawProgressBar(canvas, w, h)
        }

        private fun percentText(): String = when {
            mode == MODE_RESULT && resultOk -> "100%"
            mode == MODE_RESULT -> "ERROR"
            targetPercent != null -> "${shownProgress.coerceIn(0f, 100f).toInt()}%"
            else -> ""
        }

        private fun drawStatusIcon(canvas: Canvas) {
            val cx = dp(35f)
            val cy = dp(35f)
            val radius = dp(16f)
            canvas.drawCircle(cx, cy, radius, circleFillPaint)
            canvas.drawCircle(cx, cy, radius, circleStrokePaint)
            if (mode == MODE_RESULT) {
                if (resultOk) {
                    val check = Path().apply {
                        moveTo(cx - dp(5.5f), cy + dp(0.4f))
                        lineTo(cx - dp(1.6f), cy + dp(4.4f))
                        lineTo(cx + dp(5.8f), cy - dp(4f))
                    }
                    canvas.drawPath(check, iconPaint)
                } else {
                    canvas.drawLine(cx, cy - dp(5.8f), cx, cy + dp(1.2f), iconPaint)
                    canvas.drawCircle(cx, cy + dp(4.8f), dp(1.4f), dotPaint)
                }
            } else {
                val arrow = Path().apply {
                    moveTo(cx, cy - dp(6f))
                    lineTo(cx, cy + dp(3.5f))
                    moveTo(cx - dp(4f), cy - dp(0.4f))
                    lineTo(cx, cy + dp(3.5f))
                    lineTo(cx + dp(4f), cy - dp(0.4f))
                    moveTo(cx - dp(5.5f), cy + dp(6f))
                    lineTo(cx + dp(5.5f), cy + dp(6f))
                }
                canvas.drawPath(arrow, iconPaint)
            }
        }

        private fun drawProgressBar(canvas: Canvas, w: Float, h: Float) {
            val left = dp(16f)
            val right = w - dp(16f)
            val barHeight = dp(4.5f)
            val centerY = h - dp(14f)
            val top = centerY - barHeight / 2f
            val bottom = centerY + barHeight / 2f
            val corner = barHeight / 2f
            canvas.drawRoundRect(left, top, right, bottom, corner, corner, trackPaint)
            val trackWidth = right - left
            if (mode == MODE_RESULT) {
                canvas.drawRoundRect(left, top, right, bottom, corner, corner, fillPaint)
                return
            }
            if (targetPercent == null) {
                val segment = trackWidth * 0.32f
                val cycle = 1500f
                val phase = (SystemClock.uptimeMillis() % cycle.toLong()) / cycle
                val head = left + phase * (trackWidth + segment) - segment
                val start = maxOf(left, head)
                val end = minOf(right, head + segment)
                if (end > start + corner * 2f) {
                    canvas.drawRoundRect(start, top, end, bottom, corner, corner, fillPaint)
                }
                postInvalidateOnAnimation()
                return
            }
            val fillWidth = trackWidth * shownProgress.coerceIn(0f, 100f) / 100f
            if (fillWidth > corner * 2f) {
                canvas.drawRoundRect(left, top, left + fillWidth, bottom, corner, corner, fillPaint)
            } else if (fillWidth > 0f) {
                canvas.drawRoundRect(left, top, left + corner * 2f, bottom, corner, corner, fillPaint)
            }
        }

        private fun dp(value: Float): Float = value * density
    }
}
