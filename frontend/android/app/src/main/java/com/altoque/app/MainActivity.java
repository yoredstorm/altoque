package com.altoque.app;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    public static final String EXTRA_ACTION = "altoque_action";
    public static final String ACTION_PASTE = "paste";
    private static final long AUTO_HIDE_WINDOW_MS = 15_000L;
    private long autoHideUntil = 0L;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(AltoqueDownloaderPlugin.class);
        super.onCreate(savedInstanceState);
        handleIntent(getIntent(), false);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleIntent(intent, true);
    }

    @Override
    public void onResume() {
        super.onResume();
        final Context app = getApplicationContext();
        new Thread(() -> {
            try {
                NativeDownloadManager.INSTANCE.resumePending(app);
            } catch (Exception ignored) {
                // Pending jobs stay persisted for the next attempt.
            }
        }, "altoque-resume").start();
    }

    public boolean canAutoHideOnDownload() {
        return autoHideUntil > SystemClock.uptimeMillis();
    }

    public boolean consumeAutoHideOnDownload() {
        boolean allowed = canAutoHideOnDownload();
        autoHideUntil = 0L;
        return allowed;
    }

    private void handleIntent(Intent intent, boolean emit) {
        if (intent == null) {
            return;
        }
        String action = intent.getStringExtra(EXTRA_ACTION);
        if (action != null && !action.isEmpty()) {
            intent.removeExtra(EXTRA_ACTION);
            autoHideUntil = SystemClock.uptimeMillis() + AUTO_HIDE_WINDOW_MS;
            LaunchStore.set(action);
            if (emit) {
                emitLaunch(action);
            }
            return;
        }
        String text = extractSharedText(intent);
        if (text == null || text.isEmpty()) {
            return;
        }
        if (Intent.ACTION_SEND.equals(intent.getAction())) {
            intent.removeExtra(Intent.EXTRA_TEXT);
            intent.removeExtra(Intent.EXTRA_SUBJECT);
        } else if (Intent.ACTION_VIEW.equals(intent.getAction())) {
            intent.setData(null);
        }
        autoHideUntil = SystemClock.uptimeMillis() + AUTO_HIDE_WINDOW_MS;
        ShareStore.set(text);
        if (emit) {
            emitShare(text);
        }
    }

    private void emitShare(String text) {
        AltoqueDownloaderPlugin plugin = downloaderPlugin();
        if (plugin != null) {
            plugin.emitShare(text);
        }
    }

    private void emitLaunch(String action) {
        AltoqueDownloaderPlugin plugin = downloaderPlugin();
        if (plugin != null) {
            plugin.emitLaunch(action);
        }
    }

    private AltoqueDownloaderPlugin downloaderPlugin() {
        if (getBridge() == null || getBridge().getPlugin("AltoqueDownloader") == null) {
            return null;
        }
        Object instance = getBridge().getPlugin("AltoqueDownloader").getInstance();
        return instance instanceof AltoqueDownloaderPlugin ? (AltoqueDownloaderPlugin) instance : null;
    }

    static String extractSharedText(Intent intent) {
        if (intent == null) {
            return "";
        }
        String action = intent.getAction();
        if (Intent.ACTION_SEND.equals(action)) {
            CharSequence extra = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
            if (extra != null) {
                return extra.toString();
            }
            String title = intent.getStringExtra(Intent.EXTRA_SUBJECT);
            return title == null ? "" : title;
        }
        if (Intent.ACTION_VIEW.equals(action) && intent.getData() != null) {
            return intent.getData().toString();
        }
        return "";
    }
}
