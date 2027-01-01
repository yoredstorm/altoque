package com.altoque.app;

import android.content.ContentValues;
import android.content.Context;
import android.media.MediaScannerConnection;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;
import java.io.File;
import java.io.FileInputStream;
import java.io.OutputStream;

final class MediaPublisher {
    static final String FOLDER = "Al Toque";

    private MediaPublisher() {}

    static Uri publish(Context context, File file) throws Exception {
        String mime = mimeOf(file);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, file.getName());
            values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
            values.put(MediaStore.MediaColumns.RELATIVE_PATH, directoryFor(mime) + "/" + FOLDER);
            values.put(MediaStore.MediaColumns.IS_PENDING, 1);
            Uri collection = collectionFor(mime);
            Uri uri = context.getContentResolver().insert(collection, values);
            if (uri == null) {
                throw new IllegalStateException("No se pudo guardar el archivo.");
            }
            try (OutputStream out = context.getContentResolver().openOutputStream(uri);
                 FileInputStream in = new FileInputStream(file)) {
                if (out == null) {
                    throw new IllegalStateException("No se pudo guardar el archivo.");
                }
                byte[] buffer = new byte[64 * 1024];
                int read;
                while ((read = in.read(buffer)) != -1) {
                    out.write(buffer, 0, read);
                }
            }
            values.clear();
            values.put(MediaStore.MediaColumns.IS_PENDING, 0);
            context.getContentResolver().update(uri, values, null, null);
            return uri;
        }
        File dir = new File(Environment.getExternalStoragePublicDirectory(directoryFor(mime)), FOLDER);
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IllegalStateException("No se pudo guardar el archivo.");
        }
        File target = uniqueFile(dir, file.getName());
        try (FileInputStream in = new FileInputStream(file);
             java.io.FileOutputStream out = new java.io.FileOutputStream(target)) {
            byte[] buffer = new byte[64 * 1024];
            int read;
            while ((read = in.read(buffer)) != -1) {
                out.write(buffer, 0, read);
            }
        }
        MediaScannerConnection.scanFile(context, new String[] { target.getAbsolutePath() }, new String[] { mime }, null);
        return Uri.fromFile(target);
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

    private static File uniqueFile(File dir, String name) {
        File target = new File(dir, name);
        int n = 1;
        String stem = name.contains(".") ? name.substring(0, name.lastIndexOf('.')) : name;
        String ext = name.contains(".") ? name.substring(name.lastIndexOf('.')) : "";
        while (target.exists()) {
            target = new File(dir, stem + " (" + n + ")" + ext);
            n += 1;
        }
        return target;
    }
}
