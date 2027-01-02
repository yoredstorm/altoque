package com.altoque.app;

public final class LaunchStore {
    private static String pending = "";

    private LaunchStore() {}

    public static synchronized void set(String action) {
        pending = action == null ? "" : action;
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
