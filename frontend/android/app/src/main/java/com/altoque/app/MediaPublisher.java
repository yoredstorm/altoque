package com.altoque.app;

import android.content.ContentResolver;
import android.content.ContentUris;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.media.MediaScannerConnection;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;

final class MediaPublisher {
    static final String FOLDER = "Al Toque";

    static final class Published {
        final Uri uri;
        final String displayName;
        final boolean duplicate;

        Published(Uri uri, String displayName, boolean duplicate) {
            this.uri = uri;
            this.displayName = displayName;
            this.duplicate = duplicate;
        }
    }

    private static final class Resolution {
        final String name;
        final Uri existing;

        Resolution(String name, Uri existing) {
            this.name = name;
            this.existing = existing;
        }
    }

    private MediaPublisher() {}

    static Published publish(Context context, File file) throws Exception {
        String mime = mimeOf(file);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            Uri collection = collectionFor(mime);
            String relativePath = directoryFor(mime) + "/" + FOLDER + "/";
            Resolution resolution = resolveName(context, collection, relativePath, file.getName(), file.length());
            if (resolution.existing != null) {
                return new Published(resolution.existing, resolution.name, true);
            }
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, resolution.name);
            values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
            values.put(MediaStore.MediaColumns.RELATIVE_PATH, relativePath);
            values.put(MediaStore.MediaColumns.IS_PENDING, 1);
            Uri uri = context.getContentResolver().insert(collection, values);
            if (uri == null) {
                throw new IllegalStateException("No se pudo guardar el archivo.");
            }
            try (OutputStream out = context.getContentResolver().openOutputStream(uri);
                 FileInputStream in = new FileInputStream(file)) {
                if (out == null) {
                    throw new IllegalStateException("No se pudo guardar el archivo.");
                }
                copy(in, out);
            }
            values.clear();
            values.put(MediaStore.MediaColumns.IS_PENDING, 0);
            context.getContentResolver().update(uri, values, null, null);
            return new Published(uri, resolution.name, false);
        }
        File dir = new File(Environment.getExternalStoragePublicDirectory(directoryFor(mime)), FOLDER);
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IllegalStateException("No se pudo guardar el archivo.");
        }
        Resolution resolution = resolveLegacy(dir, file.getName(), file.length());
        if (resolution.existing != null) {
            return new Published(resolution.existing, resolution.name, true);
        }
        File target = new File(dir, resolution.name);
        try (FileInputStream in = new FileInputStream(file);
             java.io.FileOutputStream out = new java.io.FileOutputStream(target)) {
            copy(in, out);
        }
        MediaScannerConnection.scanFile(context, new String[] { target.getAbsolutePath() }, new String[] { mime }, null);
        return new Published(Uri.fromFile(target), resolution.name, false);
    }

    private static Resolution resolveName(
            Context context,
            Uri collection,
            String relativePath,
            String originalName,
            long size) {
        String stem = stemOf(originalName);
        String extension = extensionOf(originalName);
        ContentResolver resolver = context.getContentResolver();
        for (int index = 0; index < 50; index++) {
            String candidate = index == 0 ? originalName : stem + " (" + index + ")" + extension;
            try (Cursor cursor = resolver.query(
                    collection,
                    new String[] { MediaStore.MediaColumns._ID, MediaStore.MediaColumns.SIZE },
                    MediaStore.MediaColumns.RELATIVE_PATH + " = ? AND " + MediaStore.MediaColumns.DISPLAY_NAME + " = ?",
                    new String[] { relativePath, candidate },
                    null)) {
                if (cursor != null && cursor.moveToFirst()) {
                    long existingSize = cursor.getLong(1);
                    if (existingSize == size) {
                        long id = cursor.getLong(0);
                        return new Resolution(candidate, ContentUris.withAppendedId(collection, id));
                    }
                    continue;
                }
                return new Resolution(candidate, null);
            } catch (Exception ignored) {
                return new Resolution(candidate, null);
            }
        }
        return new Resolution(stem + " (" + System.currentTimeMillis() + ")" + extension, null);
    }

    private static Resolution resolveLegacy(File dir, String originalName, long size) {
        String stem = stemOf(originalName);
        String extension = extensionOf(originalName);
        for (int index = 0; index < 50; index++) {
            String candidate = index == 0 ? originalName : stem + " (" + index + ")" + extension;
            File target = new File(dir, candidate);
            if (!target.exists()) {
                return new Resolution(candidate, null);
            }
            if (target.length() == size) {
                return new Resolution(candidate, Uri.fromFile(target));
            }
        }
        return new Resolution(stem + " (" + System.currentTimeMillis() + ")" + extension, null);
    }

    private static void copy(InputStream input, OutputStream output) throws Exception {
        byte[] buffer = new byte[64 * 1024];
        int read;
        while ((read = input.read(buffer)) != -1) {
            output.write(buffer, 0, read);
        }
    }

    private static String stemOf(String name) {
        int dot = name.lastIndexOf('.');
        return dot > 0 ? name.substring(0, dot) : name;
    }

    private static String extensionOf(String name) {
        int dot = name.lastIndexOf('.');
        return dot > 0 ? name.substring(dot) : "";
    }

    static String mimeOf(File file) {
        String ext = "";
        String name = file.getName();
        int dot = name.lastIndexOf('.');
        if (dot >= 0) {
            ext = name.substring(dot + 1).toLowerCase();
        }
        String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
        return mime != null ? mime : "application/octet-stream";
    }

    private static String directoryFor(String mime) {
        if (mime.startsWith("image/")) {
            return Environment.DIRECTORY_PICTURES;
        }
        if (mime.startsWith("video/")) {
            return Environment.DIRECTORY_MOVIES;
        }
        if (mime.startsWith("audio/")) {
            return Environment.DIRECTORY_MUSIC;
        }
        return Environment.DIRECTORY_DOWNLOADS;
    }

    private static Uri collectionFor(String mime) {
        if (mime.startsWith("image/")) {
            return MediaStore.Images.Media.EXTERNAL_CONTENT_URI;
        }
        if (mime.startsWith("video/")) {
            return MediaStore.Video.Media.EXTERNAL_CONTENT_URI;
        }
        if (mime.startsWith("audio/")) {
            return MediaStore.Audio.Media.EXTERNAL_CONTENT_URI;
        }
        return MediaStore.Downloads.EXTERNAL_CONTENT_URI;
    }
}
