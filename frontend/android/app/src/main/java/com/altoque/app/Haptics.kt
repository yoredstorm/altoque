package com.altoque.app

import android.content.Context
import android.os.Build
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager

object Haptics {
    private data class Spec(val timings: LongArray, val amplitudes: IntArray)

    @Volatile private var lastPattern: String? = null
    @Volatile private var lastAt = 0L

    fun vibrate(context: Context, pattern: String) {
        val now = SystemClock.elapsedRealtime()
        if (pattern == lastPattern && now - lastAt < 350L) return
        lastPattern = pattern
        lastAt = now
        val spec = when (pattern) {
            "start" -> Spec(
                longArrayOf(0, 22, 30, 22, 30, 22, 50, 120),
                intArrayOf(0, 190, 0, 190, 0, 230, 0, 255),
            )
            "progress" -> Spec(longArrayOf(0, 26), intArrayOf(0, 210))
            "success" -> Spec(
                longArrayOf(0, 18, 24, 18, 24, 18, 30, 95),
                intArrayOf(0, 100, 0, 150, 0, 210, 0, 255),
            )
            "error" -> Spec(
                longArrayOf(0, 130, 70, 130, 70, 330),
                intArrayOf(0, 255, 0, 255, 0, 255),
            )
            "partial" -> Spec(
                longArrayOf(0, 36, 36, 36, 36, 72),
                intArrayOf(0, 185, 0, 185, 0, 230),
            )
            else -> Spec(longArrayOf(0, 16), intArrayOf(0, 150))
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
}
