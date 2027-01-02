package com.altoque.app

import android.content.Context
import android.net.Uri
import org.json.JSONObject
import java.io.BufferedOutputStream
import java.io.InputStream
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.net.URLDecoder
import java.net.URLEncoder
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class RelayServer(
    private val context: Context,
    private val files: List<RelayFile>,
    private val token: String,
    private val onLink: ((String) -> String?)? = null,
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
                socket.soTimeout = 15_000
                val input = socket.getInputStream()
                val requestLine = readLine(input) ?: return
                val headers = mutableMapOf<String, String>()
                while (true) {
                    val line = readLine(input) ?: break
                    if (line.isEmpty()) break
                    val index = line.indexOf(':')
                    if (index > 0) {
                        headers[line.substring(0, index).trim().lowercase(Locale.US)] =
                            line.substring(index + 1).trim()
                    }
                }
                val parts = requestLine.split(" ")
                if (parts.size < 2) return
                val method = parts[0]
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
                if (method == "POST" && rest == "send") {
                    handleSend(socket, input, headers)
                    return
                }
                if (method != "GET") {
                    respond(socket, 405, "text/plain; charset=utf-8", "Método no permitido".toByteArray())
                    return
                }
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

    private fun handleSend(socket: Socket, input: InputStream, headers: Map<String, String>) {
        val length = headers["content-length"]?.toIntOrNull()?.coerceIn(0, MAX_BODY_BYTES) ?: 0
        if (length <= 0) {
            respondJson(socket, false, "Envía un enlace válido.")
            return
        }
        val body = ByteArray(length)
        var read = 0
        while (read < length) {
            val value = input.read(body, read, length - read)
            if (value == -1) break
            read += value
        }
        val raw = String(body, 0, read, Charsets.UTF_8)
        val text = extractInboundText(raw)
        if (text.isNullOrBlank()) {
            respondJson(socket, false, "Pega un enlace válido.")
            return
        }
        val callback = onLink
        if (callback == null) {
            respondJson(socket, false, "No se pueden recibir enlaces ahora.")
            return
        }
        val error = callback.invoke(text)
        if (error == null) {
            respondJson(socket, true, null)
        } else {
            respondJson(socket, false, error)
        }
    }

    private fun extractInboundText(raw: String): String? {
        val trimmed = raw.trim()
        if (trimmed.startsWith("{")) {
            return runCatching { JSONObject(trimmed).optString("text") }.getOrNull()
        }
        if (trimmed.startsWith("text=") || trimmed.startsWith("url=")) {
            for (part in trimmed.split("&")) {
                val index = part.indexOf('=')
                if (index <= 0) continue
                val key = part.substring(0, index)
                if (key == "text" || key == "url") {
                    return runCatching { URLDecoder.decode(part.substring(index + 1), "UTF-8") }.getOrNull()
                }
            }
        }
        return trimmed
    }

    private fun respondJson(socket: Socket, ok: Boolean, error: String?) {
        val payload = JSONObject()
        payload.put("ok", ok)
        if (error != null) payload.put("error", error)
        respond(socket, 200, "application/json; charset=utf-8", payload.toString().toByteArray(Charsets.UTF_8))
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
        val items = if (files.isEmpty()) {
            """<p class="empty">No hay archivos recientes para descargar.</p>"""
        } else {
            val list = files.mapIndexed { index, file ->
                val label = escapeHtml(file.name)
                val size = formatSize(file.size)
                """<li><a href="/$token/f/$index"><strong>$label</strong><span>$size</span></a></li>"""
            }.joinToString("\n")
            val count = if (files.size == 1) "1 archivo listo" else "${files.size} archivos listos"
            """<p>$count · toca para descargar</p><ul>$list</ul>"""
        }
        return """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Al Toque</title>
<style>
:root{color-scheme:dark}body{margin:0;font-family:system-ui,sans-serif;background:#12100e;color:#f5f1ea;display:grid;place-items:center;min-height:100vh;padding:24px;box-sizing:border-box}
main{width:min(100%,420px)}h1{font-size:1.45rem;margin:0 0 16px}h2{font-size:1rem;margin:0 0 6px}p{margin:0 0 14px;color:#b0aaa3;line-height:1.4}ul{list-style:none;padding:0;margin:0 0 22px;display:grid;gap:10px}
a{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:16px;border-radius:12px;background:#ff3d6e;color:#14080c;text-decoration:none;font-weight:700}
strong{overflow-wrap:anywhere}span{font-weight:500;font-size:.85rem;white-space:nowrap}
.send{margin-top:22px;padding-top:20px;border-top:1px solid #3a332e;display:grid;gap:10px}
input{width:100%;box-sizing:border-box;padding:14px;border-radius:12px;border:1px solid #4a4039;background:#1c1916;color:#f5f1ea;font:inherit}
button{width:100%;padding:15px;border:0;border-radius:12px;background:#ff3d6e;color:#14080c;font:inherit;font-weight:700;cursor:pointer}
button:disabled{opacity:.6}.empty{padding:16px;border-radius:12px;background:#1c1916;color:#b0aaa3}
#send-status{min-height:1.2em;margin:0;font-size:.86rem;color:#b0aaa3}
</style></head><body><main>
<h1>Al Toque</h1>
$items
<section class="send">
<h2>Enviar enlace al teléfono</h2>
<p>Pega un enlace de TikTok, Instagram, X u otra red soportada y se descargará en el teléfono.</p>
<form id="send-form">
<input id="link" type="url" inputmode="url" placeholder="https://..." autocomplete="off" required>
<button type="submit">Descargar en el teléfono</button>
</form>
<p id="send-status" role="status"></p>
</section>
</main>
<script>
const form = document.getElementById('send-form');
const input = document.getElementById('link');
const status = document.getElementById('send-status');
form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  status.textContent = 'Enviando…';
  try {
    const res = await fetch('/$token/send', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text })
    });
    const data = await res.json();
    if (data.ok) {
      status.textContent = 'Enlace recibido. La descarga empezó en el teléfono.';
      input.value = '';
    } else {
      status.textContent = data.error || 'No se pudo enviar el enlace.';
    }
  } catch (_) {
    status.textContent = 'No se pudo conectar con el teléfono.';
  }
});
</script>
</body></html>"""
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
        private const val MAX_BODY_BYTES = 8192
    }
}
