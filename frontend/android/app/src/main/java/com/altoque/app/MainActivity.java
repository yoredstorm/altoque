package com.altoque.app;

import android.content.Intent;
import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(AltoqueDownloaderPlugin.class);
        super.onCreate(savedInstanceState);
        captureShare(getIntent(), false);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        captureShare(intent, true);
    }

    private void captureShare(Intent intent, boolean emit) {
        String text = extractSharedText(intent);
        if (text == null || text.isEmpty()) {
            return;
        }
        ShareStore.set(text);
        if (emit && getBridge() != null) {
            if (getBridge().getPlugin("AltoqueDownloader") != null) {
                AltoqueDownloaderPlugin plugin = (AltoqueDownloaderPlugin) getBridge()
                    .getPlugin("AltoqueDownloader")
                    .getInstance();
                if (plugin != null) {
                    plugin.emitShare(text);
                }
            }
        }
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
