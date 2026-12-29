from __future__ import annotations

import asyncio
import json
import logging
import random
import secrets
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from collections.abc import Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from starlette.background import BackgroundTask

from app.adapters import canonical_key, platform_name
from app.client_ip import browser_id_from_request, client_id_from_request
from app.config import settings
from app.downloader import DownloadArtifact, DownloadError, DownloadResult
from app.filenames import stamp_download_name
from app.jobs import (
    ACTIVE,
    ANALYZING,
    CANCELLED,
    DOWNLOADING,
    EXPIRED,
    FAILED,
    PACKAGING,
    PROCESSING,
    QUEUED,
    READY,
    TERMINAL,
    Job,
    JobStore,
)
from app.logging_config import configure_logging
from app.memory import read_rss_mb
from app.metrics import metrics
from app.netguard import assert_public_destination
from app.runner import run_worker_download
from app.preview import build_posters
from app.schemas import DownloadRequest
from app.url_guard import UrlGuardError, extract_and_validate_url, extract_and_validate_urls

logger = logging.getLogger("altoque")

Downloader = Callable[..., DownloadResult]

STATUS_BY_CODE = {
    "INVALID_URL": 400,
    "UNSUPPORTED_HOST": 400,
    "UNAUTHORIZED": 401,
    "PRIVATE_OR_UNAVAILABLE": 404,
    "EXPIRED": 410,
    "TOO_LARGE": 413,
    "CANCELLED": 409,
    "TIMEOUT": 504,
    "BUSY": 429,
    "RATE_LIMITED": 429,
    "DOWNLOAD_FAILED": 502,
    "NO_AUDIO_FORMAT": 502,
    "RESOURCE_LIMIT": 503,
    "PLATFORM_BLOCKED": 503,
}

RETRYABLE = {"DOWNLOAD_FAILED", "TIMEOUT"}
PERMANENT = {
    "INVALID_URL",
    "UNSUPPORTED_HOST",
    "PRIVATE_OR_UNAVAILABLE",
    "TOO_LARGE",
    "CANCELLED",
    "UNAUTHORIZED",
    "RESOURCE_LIMIT",
    "PLATFORM_BLOCKED",
    "NO_AUDIO_FORMAT",
}


def create_app(
    download_root: Path | None = None,
    downloader: Downloader | None = None,
    rate_limit: str | None = None,
    dns_check: bool = True,
    worker_command: Sequence[str] | None = None,
) -> FastAPI:
    configure_logging()
    limiter = Limiter(key_func=client_id_from_request, default_limits=[])
    root = Path(download_root or settings.download_root or tempfile.gettempdir()) / "altoque"
    root.mkdir(parents=True, exist_ok=True)
    limit = rate_limit or settings.rate_limit
    jobs = JobStore()
    global_slots = asyncio.Semaphore(settings.max_concurrent_jobs)
    client_locks: dict[str, asyncio.Lock] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        jobs.bind_loop(asyncio.get_running_loop())
        _cleanup_root(root)
        sweeper = asyncio.create_task(_sweep_jobs(jobs, root))
        try:
            yield
        finally:
            sweeper.cancel()

    app = FastAPI(title="Al Toque", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.limiter = limiter
    app.state.jobs = jobs

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-AlToque-Client"],
        expose_headers=["Content-Disposition", "Content-Length", "X-AlToque-Size"],
    )

    @app.exception_handler(UrlGuardError)
    async def url_guard_handler(_request: Request, exc: UrlGuardError) -> JSONResponse:
        return _error(exc.code, exc.message)

    @app.exception_handler(DownloadError)
    async def download_error_handler(_request: Request, exc: DownloadError) -> JSONResponse:
        return _error(exc.code, exc.message)

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(_request: Request, _exc: RateLimitExceeded) -> JSONResponse:
        response = _error("RATE_LIMITED", "Demasiadas descargas. Espera un momento.")
        response.headers["Retry-After"] = "20"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": "INVALID_URL", "message": "Pega un enlace valido."},
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        return _error("DOWNLOAD_FAILED", "No se pudo completar la descarga.")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/metrics")
    async def read_metrics(x_metrics_token: str | None = Header(default=None)):
        if not settings.metrics_token or x_metrics_token != settings.metrics_token:
            return _error("UNAUTHORIZED", "No autorizado.")
        snapshot = metrics.snapshot(jobs.active_count(), jobs.queued_count())
        api_rss = read_rss_mb()
        snapshot["apiRssMb"] = round(api_rss, 1) if api_rss is not None else None
        return snapshot

    def resolve_urls(payload: DownloadRequest) -> list[str]:
        if payload.urls:
            urls: list[str] = []
            for item in payload.urls:
                urls.extend(extract_and_validate_urls(item))
        elif payload.url and " " in payload.url:
            urls = extract_and_validate_urls(payload.url)
        else:
            urls = [extract_and_validate_url(payload.url or "")]

        unique: list[str] = []
        seen: set[str] = set()
        for url in urls:
            key = canonical_key(url)
            if key in seen:
                continue
            seen.add(key)
            unique.append(url)

        if len(unique) > settings.max_urls_per_request:
            raise UrlGuardError("INVALID_URL", "Hay demasiados enlaces en esta solicitud.")

        if dns_check:
            for url in unique:
                assert_public_destination(url)
        return unique

    async def run_download(urls: list[str], work_dir: Path, job: Job | None = None, options: DownloadRequest | None = None) -> DownloadResult:
        results: list[DownloadResult] = []
        if job:
            job.items_total = len(urls)
            job.platform = platform_name(urls[0]) if urls else None
            await _set_status(job, ANALYZING, "Detectando contenido...", 4)

        for index, url in enumerate(urls, start=1):
            if job and job.cancel_event.is_set():
                raise DownloadError("CANCELLED", "La descarga se cancelo.")
            if job:
                await _set_status(job, DOWNLOADING, f"Detectando {platform_name(url)}...", _aggregate(index - 1, len(urls), 8))

            last_error: Exception | None = None
            for attempt in range(3):
                item_dir = work_dir / f"item-{index}"
                if item_dir.exists():
                    shutil.rmtree(item_dir, ignore_errors=True)
                item_dir.mkdir(parents=True, exist_ok=True)
                try:
                    if downloader is not None:
                        result = await asyncio.wait_for(
                            asyncio.to_thread(downloader, url, item_dir),
                            timeout=settings.stage_timeout_seconds,
                        )
                    else:
                        result = await run_worker_download(
                            url,
                            item_dir,
                            settings.max_bytes,
                            timeout_seconds=settings.stage_timeout_seconds,
                            progress=(
                                (lambda message, percent: _progress(job, message, percent))
                                if job
                                else None
                            ),
                            cancel_event=job.cancel_event if job else None,
                            command=worker_command,
                            mode=options.mode if options else "auto",
                            retry_indices=options.retry_indices if options else None,
                            memory_limit_mb=settings.worker_memory_limit_mb,
                            on_memory=metrics.record_worker_memory,
                            context=job.id if job else "-",
                        )
                    if job and job.cancel_event.is_set():
                        raise DownloadError("CANCELLED", "La descarga se cancelo.")
                    results.append(result)
                    last_error = None
                    if job:
                        job.items_processed = index
                        await jobs.publish(job, force=True)
                    break
                except TimeoutError as exc:
                    last_error = DownloadError("TIMEOUT", "La descarga tardo demasiado.")
                    if attempt == 2:
                        raise last_error from exc
                    logger.warning(
                        "download.retry job=%s platform=%s attempt=%d code=TIMEOUT",
                        job.id if job else "-",
                        platform_name(url),
                        attempt + 1,
                    )
                    if job:
                        await _set_status(job, DOWNLOADING, "Reintentando...", None)
                    await asyncio.sleep((2**attempt) * 0.2 + random.random() * 0.2)
                except DownloadError as exc:
                    last_error = exc
                    if exc.code in PERMANENT or exc.code not in RETRYABLE or attempt == 2:
                        raise
                    logger.warning(
                        "download.retry job=%s platform=%s attempt=%d code=%s message=%s",
                        job.id if job else "-",
                        platform_name(url),
                        attempt + 1,
                        exc.code,
                        exc.message,
                    )
                    if job:
                        await _set_status(job, DOWNLOADING, "Reintentando...", None)
                    await asyncio.sleep((2**attempt) * 0.2 + random.random() * 0.2)
            if last_error:
                raise last_error

        if len(results) == 1:
            final = results[0]
        else:
            artifacts: list[DownloadArtifact] = []
            used_names: set[str] = set()
            for result in results:
                for artifact in result.artifacts():
                    filename = artifact.filename
                    if filename.lower() in used_names:
                        filename = f"{len(artifacts) + 1:02d}-{filename}"
                    used_names.add(filename.lower())
                    artifacts.append(
                        DownloadArtifact(
                            path=artifact.path,
                            filename=filename,
                            media_type=artifact.media_type,
                        )
                    )
            first = artifacts[0]
            recovered_counts = [item.files_recovered for item in results]
            total_counts = [item.files_total for item in results]
            counts_known = all(count is not None for count in recovered_counts) and all(
                count is not None for count in total_counts
            )
            final = DownloadResult(
                path=first.path,
                filename=first.filename,
                media_type=first.media_type,
                partial=any(item.partial for item in results),
                note=next(
                    (item.note for item in results if item.partial and item.note),
                    None,
                ),
                files=artifacts,
                files_recovered=sum(count or 0 for count in recovered_counts) if counts_known else None,
                files_total=sum(count or 0 for count in total_counts) if counts_known else None,
            )
        _enforce_result_limits(final)
        return final

    @app.post("/api/download")
    @limiter.limit(limit)
    async def download(request: Request, payload: DownloadRequest):
        urls = resolve_urls(payload)
        client_ip = client_id_from_request(request)
        await _assert_capacity(jobs, client_ip, client_ip)

        job_dir = root / uuid.uuid4().hex
        job_dir.mkdir(parents=True, exist_ok=True)
        cancel_event = threading.Event()
        shadow = Job(id=job_dir.name, urls=urls, token="", request_id=job_dir.name, client_id=client_ip, client_ip=client_ip)
        shadow.cancel_event = cancel_event
        logger.info(
            "download.start ref=%s platform=%s urls=%d",
            shadow.id,
            platform_name(urls[0]) if urls else None,
            len(urls),
        )

        try:
            async with global_slots:
                result = await asyncio.wait_for(
                    run_download(urls, job_dir, shadow),
                    timeout=settings.job_timeout_seconds,
                )
        except TimeoutError:
            cancel_event.set()
            logger.error("download.timeout ref=%s timeout_s=%d", shadow.id, settings.job_timeout_seconds)
            _cleanup(job_dir)
            return _error("TIMEOUT", "La descarga tardo demasiado.")
        except (UrlGuardError, DownloadError) as exc:
            cancel_event.set()
            logger.error(
                "download.failed ref=%s code=%s message=%s",
                shadow.id,
                exc.code,
                exc.message,
            )
            _cleanup(job_dir)
            raise
        except Exception:
            logger.exception("download.unexpected ref=%s", shadow.id)
            cancel_event.set()
            _cleanup(job_dir)
            return _error("DOWNLOAD_FAILED", "No se pudo descargar este enlace.")

        async def _release() -> None:
            _cleanup(job_dir)

        if len(result.artifacts()) > 1:
            result = _zip_result(result, job_dir)
        size = result.path.stat().st_size if result.path.exists() else 0
        logger.info("download.ready ref=%s bytes=%d", shadow.id, size)
        return FileResponse(
            path=result.path,
            filename=result.filename,
            media_type=result.media_type,
            background=BackgroundTask(_release),
            headers={"Cache-Control": "no-store", "X-AlToque-Size": str(size)},
        )

    @app.post("/api/jobs")
    @limiter.limit(limit)
    async def create_job(
        request: Request,
        payload: DownloadRequest,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        preview: bool = False,
    ):
        urls = resolve_urls(payload)
        client_ip = client_id_from_request(request)
        browser_id = browser_id_from_request(request, payload.browser_id)
        client_id = browser_id or client_ip
        if payload.retry_indices and (len(urls) != 1 or payload.mode != "auto"):
            raise DownloadError("INVALID_URL", "Solo se puede recuperar un carrusel por vez.")
        request_id = payload.request_id or idempotency_key or uuid.uuid4().hex
        await _assert_capacity(jobs, client_id, client_ip, request_id, bool(browser_id))

        job, created = await jobs.create(
            urls,
            request_id,
            client_id,
            settings.queued_ttl_seconds,
            client_ip=client_ip,
        )
        if not created:
            return {"id": job.id, "token": job.token, "reused": True}

        job.handoff = payload.handoff
        job.work_dir = root / job.id
        job.work_dir.mkdir(parents=True, exist_ok=True)
        jobs.refresh_queue_positions()
        await jobs.publish(job, force=True)
        metrics.mark_started()
        logger.info(
            "job.created job=%s platform=%s urls=%d",
            job.id,
            platform_name(urls[0]) if urls else None,
            len(urls),
        )

        async def runner() -> None:
            try:
                async with global_slots:
                    if job.cancel_event.is_set():
                        raise DownloadError("CANCELLED", "La descarga se cancelo.")
                    job.started_at = time.time()
                    job.expires_at = job.started_at + settings.job_ttl_seconds
                    job.queue_position = None
                    jobs.refresh_queue_positions()
                    await _publish_queue()
                    job.result = await asyncio.wait_for(
                        run_download(urls, job.work_dir, job, payload),
                        timeout=settings.job_timeout_seconds,
                    )
                    if preview and not job.cancel_event.is_set():
                        # The preview is optional and shares the existing global worker slot.
                        try:
                            job.posters = await build_posters(job.result.artifacts(), settings.blob_threshold_bytes)
                        except Exception:
                            logger.info("job.preview_unavailable job=%s", job.id)
                if job.cancel_event.is_set() or job.status == CANCELLED:
                    raise DownloadError("CANCELLED", "La descarga se cancelo.")
                if job.result and job.result.partial:
                    job.message = job.result.note or "Recuperacion parcial."
                    job.content_type = job.result.media_type
                job.status = READY
                job.percent = 100
                artifacts = job.result.artifacts() if job.result else []
                if job.result and job.result.partial:
                    job.message = job.result.note or "Recuperacion parcial."
                elif len(artifacts) > 1:
                    job.message = f"{len(artifacts)} archivos listos."
                else:
                    job.message = "Archivo listo."
                job.finished_at = time.time()
                size = job.result.total_size() if job.result else 0
                metrics.mark_completed(job.platform, size)
                logger.info(
                    "job.ready job=%s platform=%s bytes=%d files=%d elapsed_s=%.1f",
                    job.id,
                    job.platform,
                    size,
                    len(artifacts),
                    job.finished_at - (job.started_at or job.created_at),
                )
            except DownloadError as exc:
                logger.error(
                    "job.failed job=%s platform=%s code=%s message=%s elapsed_s=%.1f",
                    job.id,
                    job.platform,
                    exc.code,
                    exc.message,
                    time.time() - (job.started_at or job.created_at),
                )
                _fail_job(job, exc.code, exc.message)
            except UrlGuardError as exc:
                logger.error(
                    "job.failed job=%s platform=%s code=%s message=%s",
                    job.id,
                    job.platform,
                    exc.code,
                    exc.message,
                )
                _fail_job(job, exc.code, exc.message)
            except TimeoutError:
                logger.error(
                    "job.timeout job=%s platform=%s timeout_s=%d",
                    job.id,
                    job.platform,
                    settings.job_timeout_seconds,
                )
                job.cancel_event.set()
                _fail_job(job, "TIMEOUT", "La descarga tardo demasiado.")
            except Exception:
                logger.exception("job.crashed job=%s platform=%s", job.id, job.platform)
                _fail_job(job, "DOWNLOAD_FAILED", "No se pudo descargar este enlace.")
            if job.status != READY and job.work_dir:
                _cleanup(job.work_dir)
            jobs.refresh_queue_positions()
            await jobs.publish(job, force=True)
            await _publish_queue()

        asyncio.create_task(runner())
        return {"id": job.id, "token": job.token, "reused": False}

    @app.get("/api/jobs/{job_id}")
    async def job_status(job_id: str, token: str):
        job = _authorized_job(jobs, job_id, token)
        return job.snapshot()

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: str, token: str):
        job = _authorized_job(jobs, job_id, token)
        queue: asyncio.Queue = asyncio.Queue()
        job.listeners.append(queue)
        replay = job.history or [job.snapshot()]
        for item in replay:
            await queue.put(item)

        async def stream():
            try:
                while True:
                    try:
                        payload = await asyncio.wait_for(queue.get(), timeout=12)
                    except TimeoutError:
                        yield ": ping\n\n"
                        if job.status in TERMINAL:
                            break
                        continue
                    yield f"data: {json.dumps(payload)}\n\n"
                    if payload.get("status") in TERMINAL:
                        break
            finally:
                if queue in job.listeners:
                    job.listeners.remove(queue)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    @app.post("/api/jobs/{job_id}/cancel")
    async def cancel_job(job_id: str, token: str):
        job = _authorized_job(jobs, job_id, token)
        if job.status in TERMINAL:
            return job.snapshot()
        job.cancel_event.set()
        job.status = CANCELLED
        job.message = "Descarga cancelada."
        job.error_code = "CANCELLED"
        job.finished_at = time.time()
        job.queue_position = None
        metrics.mark_cancelled()
        logger.info("job.cancel job=%s", job.id)
        # The runner kills the worker process and removes the work dir after it exits.
        jobs.refresh_queue_positions()
        await jobs.publish(job, force=True)
        await _publish_queue()
        return job.snapshot()

    @app.post("/api/jobs/{job_id}/transfer")
    async def issue_transfer(job_id: str, token: str = Form(), revoke: bool = Form(False)):
        job = _authorized_job(jobs, job_id, token)
        if revoke:
            job.transfer_key = None
            return {"revoked": True}
        now = time.time()
        if (not job.handoff or job.status != READY or not job.result
                or len(job.result.artifacts()) != 1 or job.expires_at <= now):
            raise DownloadError("EXPIRED", "Archivo no disponible.")
        job.transfer_key = secrets.token_urlsafe(32)
        job.transfer_until = min(now + 60, job.expires_at)
        return JSONResponse({"key": job.transfer_key, "seconds": int(job.transfer_until - now)},
                            headers={"Cache-Control": "no-store"})

    @app.post("/api/jobs/{job_id}/receive")
    async def receive_transfer(job_id: str, key: str = Form()):
        job = jobs.get(job_id)
        if (not job or not job.transfer_key or not key.isascii()
                or not secrets.compare_digest(job.transfer_key, key)
                or time.time() >= job.transfer_until or not job.result or job.status != READY):
            raise DownloadError("EXPIRED", "El QR ya se usó o caducó.")
        # Consume before yielding control so concurrent scans cannot reuse the key.
        job.transfer_key = None
        artifact = job.result.artifacts()[0]
        return FileResponse(artifact.path, filename=artifact.filename, media_type=artifact.media_type,
                            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/jobs/{job_id}/file")
    async def job_file(job_id: str, token: str):
        job = _authorized_job(jobs, job_id, token)
        if job.status != READY or not job.result:
            return _error("DOWNLOAD_FAILED", "El archivo ya no esta disponible.")
        artifacts = job.result.artifacts()
        if len(artifacts) != 1:
            return _error("DOWNLOAD_FAILED", "Este trabajo tiene varios archivos.")
        artifact = artifacts[0]
        if not artifact.path.exists():
            return _error("DOWNLOAD_FAILED", "El archivo ya no esta disponible.")
        size = artifact.path.stat().st_size

        async def _release() -> None:
            if job.handoff:
                job.expires_at = min(job.expires_at, time.time() + 120)
                return
            if job.work_dir:
                _cleanup(job.work_dir)
            job.result = None

        return FileResponse(
            path=artifact.path,
            filename=artifact.filename,
            media_type=artifact.media_type,
            background=BackgroundTask(_release),
            headers={"Cache-Control": "no-store", "X-AlToque-Size": str(size)},
        )

    @app.get("/api/jobs/{job_id}/files/{index}")
    async def job_file_part(job_id: str, index: int, token: str):
        job = _authorized_job(jobs, job_id, token)
        if job.status != READY or not job.result:
            return _error("DOWNLOAD_FAILED", "El archivo ya no esta disponible.")
        artifacts = job.result.artifacts()
        if index < 1 or index > len(artifacts):
            return _error("DOWNLOAD_FAILED", "El archivo ya no esta disponible.")
        artifact = artifacts[index - 1]
        if not artifact.path.exists():
            return _error("DOWNLOAD_FAILED", "El archivo ya no esta disponible.")
        size = artifact.path.stat().st_size

        async def _release_part() -> None:
            job.served_files.add(index)
            if len(job.served_files) >= len(artifacts):
                if job.work_dir:
                    _cleanup(job.work_dir)
                job.result = None

        return FileResponse(
            path=artifact.path,
            filename=artifact.filename,
            media_type=artifact.media_type,
            background=BackgroundTask(_release_part),
            headers={"Cache-Control": "no-store", "X-AlToque-Size": str(size)},
        )

    async def _publish_queue() -> None:
        for queued in jobs.refresh_queue_positions():
            await jobs.publish(queued, force=True)

    async def _set_status(job: Job, status: str, message: str, percent: int | None) -> None:
        if job.status == CANCELLED:
            raise DownloadError("CANCELLED", "La descarga se cancelo.")
        job.status = status
        job.message = message
        if percent is not None:
            job.percent = min(percent, 99)
        await jobs.publish(job, force=True)

    def _progress(job: Job | None, message: str, percent: int | None) -> None:
        if not job or job.status in TERMINAL:
            return
        job.message = message
        if percent is not None:
            job.percent = min(max(percent, 0), 99)
        if "Descargando" in message:
            job.status = DOWNLOADING
        elif "Preparando" in message or "Buscando" in message or "Convirtiendo" in message:
            job.status = PROCESSING
        elif "Empaquetando" in message:
            job.status = PACKAGING
        jobs.publish_threadsafe(job)

    return app


async def _assert_capacity(
    jobs: JobStore,
    client_id: str,
    client_ip: str,
    request_id: str | None = None,
    browser_scoped: bool = False,
) -> None:
    if request_id:
        existing = None
        # Reused idempotent jobs skip capacity checks.
        for job in list(getattr(jobs, "_jobs", {}).values()):
            if job.request_id == request_id and job.status != EXPIRED:
                existing = job
                break
        if existing:
            return
    client_limit = settings.max_jobs_per_client if browser_scoped else settings.max_jobs_per_ip
    if jobs.client_active_count(client_id) >= client_limit:
        raise DownloadError("BUSY", "Ya hay una descarga en curso.")
    if jobs.ip_active_count(client_ip) >= settings.max_jobs_per_ip:
        raise DownloadError("BUSY", "Hay demasiadas descargas en espera.")
    if jobs.active_count() >= settings.max_concurrent_jobs + settings.max_queued_jobs:
        raise DownloadError("BUSY", "Hay demasiadas descargas en espera.")
    if jobs.queued_count() >= settings.max_queued_jobs:
        raise DownloadError("BUSY", "Hay demasiadas descargas en espera.")


def _authorized_job(jobs: JobStore, job_id: str, token: str) -> Job:
    job = jobs.get(job_id)
    if not job or not job.matches_token(token):
        raise DownloadError("UNAUTHORIZED", "No autorizado.")
    if job.status == EXPIRED:
        raise DownloadError("EXPIRED", "La descarga expiro.")
    return job


def _fail_job(job: Job, code: str, message: str) -> None:
    if job.status == CANCELLED:
        return
    job.status = FAILED if code != "CANCELLED" else CANCELLED
    job.error_code = code
    job.message = message
    job.finished_at = time.time()
    job.queue_position = None
    metrics.mark_failed(job.platform, code)


def _enforce_result_limits(result: DownloadResult) -> None:
    size = result.total_size()
    limit = settings.max_zip_bytes if result.media_type == "application/zip" else settings.max_job_bytes
    if size > limit:
        raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")


def _zip_result(result: DownloadResult, dest: Path) -> DownloadResult:
    zip_name = stamp_download_name("al-toque-carrusel.zip")
    zip_path = dest / zip_name
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as archive:
        for artifact in result.artifacts():
            archive.write(artifact.path, arcname=artifact.filename)
    if zip_path.stat().st_size > settings.max_zip_bytes:
        raise DownloadError("TOO_LARGE", "El archivo supera el tamano maximo permitido.")
    return DownloadResult(
        path=zip_path,
        filename=zip_name,
        media_type="application/zip",
        partial=result.partial,
        note=result.note,
        files_recovered=result.files_recovered,
        files_total=result.files_total,
    )


def _aggregate(done: int, total: int, floor: int) -> int:
    if total <= 0:
        return floor
    return min(90, floor + int((done / total) * 80))


async def _sweep_jobs(jobs: JobStore, root: Path) -> None:
    while True:
        await asyncio.sleep(30)
        expired = await jobs.expire_stale(settings.job_ttl_seconds, settings.queued_ttl_seconds)
        for job in expired:
            if job.work_dir:
                _cleanup(job.work_dir)
            await jobs.drop(job.id)
        _enforce_temp_budget(root)


def _cleanup_root(root: Path) -> None:
    if not root.exists():
        return
    for child in root.iterdir():
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)


def _enforce_temp_budget(root: Path) -> None:
    total = 0
    for path in root.rglob("*"):
        if path.is_file():
            total += path.stat().st_size
    if total <= settings.max_temp_bytes:
        return
    logger.warning("Temporary storage budget exceeded")


def _error(code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=STATUS_BY_CODE.get(code, 400),
        content={"error": code, "message": message},
        headers={"Cache-Control": "no-store"},
    )


def _cleanup(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


app = create_app()
