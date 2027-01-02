package com.altoque.app

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action
        if (action != Intent.ACTION_BOOT_COMPLETED && action != Intent.ACTION_MY_PACKAGE_REPLACED) {
            return
        }
        val app = context.applicationContext
        Thread({
            try {
                NativeDownloadManager.resumePending(app)
            } catch (_: Exception) {
                // The queue stays persisted and resumes next time the app opens.
            }
        }, "altoque-boot").start()
    }
}
