package com.altoque.app

import android.content.Context
import android.os.Environment
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

object NativeDownloadManager {
    data class Job(
        val id: String,
        val url: String,
        val mode: String,
        val origin: String,
        val createdAt: Long,
        var status: String,
    )

    data class JobFile(
        val path: String,
        val webPath: String,
        val filename: String,
        val mimeType: String,
        val size: Long,
        val poster: String?,
    )

    data class JobResult(
        val files: List<JobFile>,
        val message: String,
        val ephemeral: Boolean,
    )

    class UiCallbacks(
        val onProgress: (String, Int?) -> Unit,
        val onSuccess: (JobResult) -> Unit,
        val onError: (String) -> Unit,
    )

    private const val STATUS_PENDING = "pending"
    private const val STATUS_RUNNING = "running"
    private const val PREFS = "altoque_queue"
    private const val KEY_JOBS = "jobs"
    private const val MAX_QUEUE = 12

    private val lock = Any()
    private var appContext: Context? = null
    private val jobs = mutableListOf<Job>()
    private val uiCallbacks = mutableMapOf<String, UiCallbacks>()
    private var currentJob: Job? = null
    private var currentEngine: DownloadEngine? = null
    private var currentWorkDir: File? = null
    private var worker: Thread? = null
    private var lastPublishedFiles: List<RelayServer.RelayFile> = emptyList()
    private var progressBucket = 0
    private var lastProgressHaptic = 0L

    fun ensureInit(context: Context) {
        val app = context.applicationContext
        synchronized(lock) {
            if (appContext == null) {
                appContext = app
                loadLocked(app)
                OverlayBubble.onTap = { cancelCurrentJob() }
            }
        }
        AppMaintenance.schedule(app)
    }

    fun enqueue(
        context: Context,
        url: String,
        mode: String,
        origin: String,
        callbacks: UiCallbacks? = null,
    ): Job? {
        ensureInit(context)
        val app = appContext ?: context.applicationContext
        val job = Job(
            id = UUID.randomUUID().toString(),
            url = url,
            mode = mode,
            origin = origin,
            createdAt = System.currentTimeMillis(),
            status = STATUS_PENDING,
        )
        synchronized(lock) {
            val active = jobs.count { it.status == STATUS_PENDING || it.status == STATUS_RUNNING }
            if (active >= MAX_QUEUE) return null
            jobs.add(job)
            if (callbacks != null) {
                uiCallbacks[job.id] = callbacks
            }
            persistLocked(app)
        }
        startWorker(app)
        return job
    }

    fun resumePending(context: Context) {
        ensureInit(context)
        val app = appContext ?: return
        cleanupWorkDirsAsync(app)
        val hasPending = synchronized(lock) { jobs.any { it.status == STATUS_PENDING } }
        if (hasPending) {
            startWorker(app)
        }
    }

    fun cancelJob(jobId: String) {
        var callback: UiCallbacks? = null
        var engineToCancel: DownloadEngine? = null
        synchronized(lock) {
            val current = currentJob
            if (current != null && current.id == jobId) {
                engineToCancel = currentEngine
            } else {
                val index = jobs.indexOfFirst { it.id == jobId && it.status == STATUS_PENDING }
                if (index >= 0) {
                    jobs.removeAt(index)
                    callback = uiCallbacks.remove(jobId)
                    appContext?.let { persistLocked(it) }
                }
            }
        }
        engineToCancel?.cancel()
        callback?.onError?.invoke("Descarga cancelada.")
    }

    fun cancelUiJobs() {
        val ids = synchronized(lock) { uiCallbacks.keys.toList() }
        for (id in ids) {
            cancelJob(id)
        }
    }

    fun cancelCurrentJob() {
        val id = synchronized(lock) { currentJob?.id } ?: return
        cancelJob(id)
    }

    fun isBusy(): Boolean = synchronized(lock) {
        currentJob != null || jobs.any { it.status == STATUS_RUNNING }
    }

    fun lastPublished(): List<RelayServer.RelayFile> = synchronized(lock) { lastPublishedFiles }

    fun hasPendingJobs(): Boolean = synchronized(lock) { jobs.any { it.status == STATUS_PENDING } }

    fun cleanupWorkDirs(context: Context) {
        val app = context.applicationContext
        synchronized(lock) {
            val keep = mutableSetOf<String>()
            currentWorkDir?.let { keep.add(it.name) }
            for (job in jobs) {
                if (job.status == STATUS_PENDING || job.status == STATUS_RUNNING) {
                    keep.add("job-${job.id}")
                }
            }
            val root = workRoot(app)
            root.listFiles()?.forEach { dir ->
                if (dir.isDirectory && dir.name.startsWith("job-") && !keep.contains(dir.name)) {
                    dir.deleteRecursively()
                }
            }
        }
    }

    fun cleanupWorkDirsAsync(context: Context) {
        val app = context.applicationContext
        Thread({ cleanupWorkDirs(app) }, "altoque-cleanup").start()
    }

    fun prependPrepareForeground(context: Context): Boolean {
        val hasWork = synchronized(lock) {
            jobs.any { it.status == STATUS_PENDING || it.status == STATUS_RUNNING }
        }
        if (!hasWork) return false
        return DownloadService.start(context.applicationContext, "Preparando descarga…")
    }

    private fun startWorker(app: Context) {
        synchronized(lock) {
            if (worker?.isAlive == true) return
            val thread = Thread({ processLoop(app) }, "altoque-queue")
            worker = thread
            thread.start()
        }
    }

    private fun processLoop(app: Context) {
        while (true) {
            val job = synchronized(lock) {
                jobs.firstOrNull { it.status == STATUS_PENDING }
            } ?: break
            if (!DownloadService.start(app, "Preparando descarga…")) {
                break
            }
            val workDir = File(workRoot(app), "job-${job.id}")
            synchronized(lock) {
                job.status = STATUS_RUNNING
                currentJob = job
                currentWorkDir = workDir
                progressBucket = 0
                lastProgressHaptic = 0L
                persistLocked(app)
            }
            Haptics.vibrate(app, "start")
            val engine = DownloadEngine(
                app,
                workDir,
                object : DownloadEngine.Callbacks {
                    override fun onProgress(message: String, percent: Int?) {
                        handleProgress(app, job, message, percent)
                    }
                },
            )
            synchronized(lock) { currentEngine = engine }
            var result: DownloadEngine.EngineResult? = null
            var failure: DownloadEngine.Failure? = null
            var unexpected: Throwable? = null
            try {
                workDir.mkdirs()
                result = engine.run(job.url, job.mode)
            } catch (f: DownloadEngine.Failure) {
                failure = f
            } catch (exc: Throwable) {
                unexpected = exc
            }
            val callbacks: UiCallbacks?
            var hadResult = false
            synchronized(lock) {
                callbacks = uiCallbacks.remove(job.id)
                currentEngine = null
                currentJob = null
                currentWorkDir = null
                jobs.removeAll { it.id == job.id }
                persistLocked(app)
                if (result != null && result.relayFiles.isNotEmpty()) {
                    lastPublishedFiles = result.relayFiles
                }
            }
            val keepPreviewDir = job.origin == "ui" && callbacks != null
            if (result != null) {
                hadResult = true
                val jobResult = JobResult(
                    files = result.files.map {
                        JobFile(
                            path = it.path,
                            webPath = it.path,
                            filename = it.filename,
                            mimeType = it.mimeType,
                            size = it.size,
                            poster = it.poster,
                        )
                    },
                    message = result.message,
                    ephemeral = result.ephemeral,
                )
                DownloadService.postResult(app, result.message, result.uris)
                Haptics.vibrate(app, "success")
                if (!keepPreviewDir) {
                    workDir.deleteRecursively()
                }
                callbacks?.onSuccess?.invoke(jobResult)
            } else {
                val message = when {
                    failure != null -> failure.userMessage
                    unexpected != null -> "No se pudo descargar este enlace."
                    else -> "No se pudo descargar este enlace."
                }
                val cancelled = failure?.cancelled == true ||
                    message.contains("cancelada", ignoreCase = true)
                if (cancelled) {
                    workDir.deleteRecursively()
                    OverlayBubble.hide()
                    callbacks?.onError?.invoke("Descarga cancelada.")
                } else {
                    hadResult = true
                    DownloadService.postFailure(app, message)
                    Haptics.vibrate(app, "error")
                    workDir.deleteRecursively()
                    callbacks?.onError?.invoke(message)
                }
            }
            val hasMore = synchronized(lock) { jobs.any { it.status == STATUS_PENDING } }
            if (!hasMore) {
                DownloadService.stop(app, hideBubble = hadResult)
            }
        }
    }

    private fun handleProgress(app: Context, job: Job, message: String, percent: Int?) {
        DownloadService.update(app, message, percent)
        val value = percent
        if (value != null && value < 100) {
            val bucket = value / 25
            val now = System.currentTimeMillis()
            if (bucket > progressBucket && now - lastProgressHaptic > 4500) {
                progressBucket = bucket
                lastProgressHaptic = now
                Haptics.vibrate(app, "progress")
            }
        }
        val callback = synchronized(lock) { uiCallbacks[job.id] }
        callback?.onProgress?.invoke(message, percent)
    }

    private fun workRoot(context: Context): File =
        context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: context.filesDir

    private fun persistLocked(context: Context) {
        val array = JSONArray()
        for (job in jobs) {
            if (job.status == STATUS_PENDING || job.status == STATUS_RUNNING) {
                val item = JSONObject()
                item.put("id", job.id)
                item.put("url", job.url)
                item.put("mode", job.mode)
                item.put("origin", job.origin)
                item.put("createdAt", job.createdAt)
                item.put("status", job.status)
                array.put(item)
            }
        }
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_JOBS, array.toString())
            .apply()
    }

    private fun loadLocked(context: Context) {
        jobs.clear()
        val raw = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY_JOBS, null)
            ?: return
        try {
            val array = JSONArray(raw)
            for (index in 0 until array.length()) {
                val item = array.optJSONObject(index) ?: continue
                val id = item.optString("id")
                val url = item.optString("url")
                if (id.isEmpty() || url.isEmpty()) continue
                val mode = item.optString("mode", "auto")
                val origin = item.optString("origin", "share")
                val createdAt = item.optLong("createdAt", System.currentTimeMillis())
                jobs.add(
                    Job(
                        id = id,
                        url = url,
                        mode = mode,
                        origin = origin,
                        createdAt = createdAt,
                        status = STATUS_PENDING,
                    ),
                )
            }
        } catch (_: Exception) {
            jobs.clear()
        }
        persistLocked(context)
    }
}
