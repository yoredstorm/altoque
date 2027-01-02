package com.altoque.app

import android.content.Context
import android.net.Uri
import java.io.BufferedOutputStream
import java.io.InputStream
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.net.URLEncoder
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class RelayServer(
    private val context: Context,
    private val files: List<RelayFile>,
    private val token: String,
) {
    data class RelayFile(val uri: Uri, val name: String, val mime: String, val size: Long)

    private var serverSocket: ServerSocket? = null
    private var pool: ExecutorService? = null
    private var timer: Thread? = null
    @Volatile private var stopped = false
    @Volatile private var expiresAt = 0L
    private var port = 0

    fun start(): Boolean {
        return try {
            val socket = ServerSocket(0)
            serverSocket = socket
            port = socket.localPort
            expiresAt = System.currentTimeMillis() + TTL_MS
            val executor = Executors.newCachedThreadPool()
            pool = executor
            Thread({
                while (!stopped) {
                    try {
                        val client = socket.accept()
                        executor.execute { handle(client) }
                    } catch (_: SocketException) {
                        break
                    } catch (_: Exception) {
                        if (stopped) break
                    }
                }
            }, "altoque-relay-accept").start()
            timer = Thread({
                try {
                    Thread.sleep(TTL_MS)
                } catch (_: InterruptedException) {
                    return@Thread
                }
                stop()
            }, "altoque-relay-ttl").apply {
                isDaemon = true
                start()
            }
            true
        } catch (_: Exception) {
            stop()
            false
        }
    }

    fun stop() {
        stopped = true
        runCatching { serverSocket?.close() }
        runCatching { pool?.shutdownNow() }
        serverSocket = null
        pool = null
        timer?.interrupt()
        timer = null
    }

    fun url(): String? {
        val host = localIpv4() ?: return null
        return "http://$host:$port/$token/"
    }

    private fun handle(client: Socket) {
        client.use { socket ->
            try {
                socket.soTimeout = 10_000
                val input = socket.getInputStream()
                val requestLine = readLine(input) ?: return
                while (true) {
                    val line = readLine(input) ?: break
                    if (line.isEmpty()) break
                }
                val parts = requestLine.split(" ")
                if (parts.size < 2 || parts[0] != "GET") {
                    respond(socket, 405, "text/plain; charset=utf-8", "Método no permitido".toByteArray())
                    return
                }
                if (stopped || System.currentTimeMillis() > expiresAt) {
                    respond(socket, 410, "text/plain; charset=utf-8", "QR caducado".toByteArray())
                    return
                }
                val rawPath = parts[1].substringBefore('?')
                val prefix = "/$token/"
                if (rawPath != "/$token" && !rawPath.startsWith(prefix)) {
                    respond(socket, 404, "text/plain; charset=utf-8", "No encontrado".toByteArray())
                    return
                }
                val rest = if (rawPath == "/$token" || rawPath == prefix) "" else rawPath.removePrefix(prefix)
                if (rest.isEmpty()) {
                    respond(socket, 200, "text/html; charset=utf-8", indexHtml().toByteArray(Charsets.UTF_8))
                    return
                }
                if (rest.startsWith("f/")) {
                    val index = rest.removePrefix("f/").toIntOrNull() ?: -1
                    val file = files.getOrNull(index)
                    if (file == null) {
                        respond(socket, 404, "text/plain; charset=utf-8", "No encontrado".toByteArray())
                        return
                    }
                    streamFile(socket, file)
                    return
                }
                respond(socket, 404, "text/plain; charset=utf-8", "No encontrado".toByteArray())
            } catch (_: Exception) {
                // Client disconnected or timed out.
            }
        }
    }

    private fun readLine(input: InputStream): String? {
        val buffer = StringBuilder()
        var last = 0
        while (buffer.length < 8192) {
            val value = input.read()
            if (value == -1) return if (buffer.isEmpty()) null else buffer.toString()
            if (value == '\n'.code) {
                if (last == '\r'.code && buffer.isNotEmpty()) {
                    buffer.deleteCharAt(buffer.length - 1)
                }
                return buffer.toString()
            }
            buffer.append(value.toChar())
            last = value
        }
        return buffer.toString()
    }

    private fun respond(socket: Socket, status: Int, type: String, body: ByteArray) {
        val header = "HTTP/1.1 $status ${reason(status)}\r\n" +
            "Content-Type: $type\r\n" +
            "Content-Length: ${body.size}\r\n" +
            "Cache-Control: no-store\r\n" +
            "Connection: close\r\n\r\n"
        val out = BufferedOutputStream(socket.getOutputStream())
        out.write(header.toByteArray(Charsets.US_ASCII))
        out.write(body)
        out.flush()
    }

    private fun streamFile(socket: Socket, file: RelayFile) {
        val stream = context.contentResolver.openInputStream(file.uri)
        if (stream == null) {
            respond(socket, 404, "text/plain; charset=utf-8", "No encontrado".toByteArray())
            return
        }
        val encodedName = URLEncoder.encode(file.name, "UTF-8").replace("+", "%20")
        val safeAscii = file.name.replace(Regex("[^\\x20-\\x7E]"), "_")
            .replace("\"", "")
            .replace("\r", "")
            .replace("\n", "")
        val header = "HTTP/1.1 200 OK\r\n" +
            "Content-Type: ${file.mime}\r\n" +
            "Content-Length: ${file.size}\r\n" +
            "Content-Disposition: attachment; filename=\"$safeAscii\"; filename*=UTF-8''$encodedName\r\n" +
            "Cache-Control: no-store\r\n" +
            "Connection: close\r\n\r\n"
        stream.use { input ->
            val out = BufferedOutputStream(socket.getOutputStream())
            out.write(header.toByteArray(Charsets.UTF_8))
            input.copyTo(out, 64 * 1024)
            out.flush()
        }
    }

    private fun indexHtml(): String {
        val token = this.token
        val items = files.mapIndexed { index, file ->
            val label = escapeHtml(file.name)
            val size = formatSize(file.size)
            """<li><a href="/$token/f/$index"><strong>$label</strong><span>$size</span></a></li>"""
        }.joinToString("\n")
        val count = if (files.size == 1) "1 archivo listo" else "${files.size} archivos listos"
        return """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Al Toque</title>
<style>
:root{color-scheme:dark}body{margin:0;font-family:system-ui,sans-serif;background:#12100e;color:#f5f1ea;display:grid;place-items:center;min-height:100vh;padding:24px;box-sizing:border-box}
main{width:min(100%,420px)}h1{font-size:1.35rem;margin:0 0 6px}p{margin:0 0 18px;color:#b0aaa3}ul{list-style:none;padding:0;margin:0;display:grid;gap:10px}
a{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:16px;border-radius:12px;background:#ff3d6e;color:#14080c;text-decoration:none;font-weight:700}
strong{overflow-wrap:anywhere}span{font-weight:500;font-size:.85rem;white-space:nowrap}
</style></head><body><main><h1>Al Toque</h1><p>$count · toca para descargar</p><ul>$items</ul></main></body></html>"""
    }

    private fun escapeHtml(value: String): String =
        value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;")

    private fun formatSize(bytes: Long): String = when {
        bytes >= 1024L * 1024L -> String.format(Locale.US, "%.1f MB", bytes / (1024.0 * 1024.0))
        bytes >= 1024L -> "${bytes / 1024} KB"
        else -> "$bytes B"
    }

    private fun reason(status: Int): String = when (status) {
        200 -> "OK"
        404 -> "Not Found"
        405 -> "Method Not Allowed"
        410 -> "Gone"
        else -> "OK"
    }

    private fun localIpv4(): String? {
        return try {
            val interfaces = NetworkInterface.getNetworkInterfaces() ?: return null
            var fallback: String? = null
            for (iface in interfaces) {
                if (!iface.isUp || iface.isLoopback) continue
                val name = iface.name.lowercase(Locale.US)
                if (name.startsWith("rmnet") || name.startsWith("ccmni") ||
                    name.startsWith("pdp") || name.startsWith("ppp") ||
                    name.startsWith("tun") || name.startsWith("clat")
                ) {
                    continue
                }
                for (address in iface.inetAddresses) {
                    if (address is Inet4Address && !address.isLoopbackAddress && !address.isLinkLocalAddress) {
                        if (address.isSiteLocalAddress) return address.hostAddress
                        if (fallback == null) fallback = address.hostAddress
                    }
                }
            }
            fallback
        } catch (_: Exception) {
            null
        }
    }

    companion object {
        const val TTL_SECONDS = 300
        private const val TTL_MS = TTL_SECONDS * 1000L
    }
}
