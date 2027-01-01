package com.altoque.app;

public final class ShareStore {
    private static String pending = "";

    private ShareStore() {}

    public static synchronized void set(String text) {
        pending = text == null ? "" : text;
    }

    public static synchronized String take() {
        String value = pending;
        pending = "";
        return value;
    }

    public static synchronized String peek() {
        return pending;
    }
}
