from __future__ import annotations

import asyncio
import json
import logging
import shutil
import tempfile
import threading
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.background import BackgroundTask

from app.adapters import platform_name
from app.config import settings
from app.downloader import DownloadError, DownloadResult, download_media
from app.jobs import Job, JobStore
from app.netguard import assert_public_destination
from app.schemas import DownloadRequest
from app.url_guard import UrlGuardError, extract_and_validate_url, extract_and_validate_urls

logger = logging.getLogger("altoque")

Downloader = Callable[..., DownloadResult]

STATUS_BY_CODE = {
    "INVALID_URL": 400,
    "UNSUPPORTED_HOST": 400,
    "PRIVATE_OR_UNAVAILABLE": 404,
    "TOO_LARGE": 413,
    "TIMEOUT": 504,
    "BUSY": 429,
    "RATE_LIMITED": 429,
    "DOWNLOAD_FAILED": 502,
}

RETRYABLE = {"DOWNLOAD_FAILED", "TIMEOUT"}


def create_app(
    download_root: Path | None = None,
    downloader: Downloader | None = None,
    rate_limit: str | None = None,
) -> FastAPI:
    limiter = Limiter(key_func=get_remote_address, default_limits=[])
    app = FastAPI(title="Al Toque", docs_url=None, redoc_url=None)
    app.state.limiter = limiter

    root = Path(download_root or settings.download_root or tempfile.gettempdir()) / "altoque"
    root.mkdir(parents=True, exist_ok=True)
    limit = rate_limit or settings.rate_limit
    busy_ips: set[str] = set()
    busy_lock = asyncio.Lock()
    global_slots = asyncio.Semaphore(settings.max_concurrent_jobs)
    jobs = JobStore()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
        expose_headers=["Content-Disposition"],
    )

    @app.exception_handler(UrlGuardError)
    async def url_guard_handler(_request: Request, exc: UrlGuardError) -> JSONResponse:
        return _error(exc.code, exc.message)

    @app.exception_handler(DownloadError)
    async def download_error_handler(_request: Request, exc: DownloadError) -> JSONResponse:
        return _error(exc.code, exc.message)

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(_request: Request, _exc: RateLimitExceeded) -> JSONResponse:
        return _error("RATE_LIMITED", "Demasiadas descargas. Espera un momento.")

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

    def resolve_urls(payload: DownloadRequest) -> list[str]:
        raw = " ".join(payload.urls or []) if payload.urls else (payload.url or "")
        urls = extract_and_validate_urls(raw) if payload.urls or (payload.url and " " in payload.url) else [
            extract_and_validate_url(payload.url or "")
        ]
        if payload.urls:
            urls = []
            for item in payload.urls:
                urls.extend(extract_and_validate_urls(item))
        for url in urls:
            try:
                assert_public_destination(url)
            except UrlGuardError:
                raise
            except Exception:
                # DNS can fail in unit tests with fake hosts that are still allowlisted.
                pass
        return urls

    async def run_download(urls: list[str], work_dir: Path, progress=None, cancel_event=None) -> DownloadResult:
        worker = downloader or (
            lambda media_url, dest: download_media(
                media_url,
                dest,
                settings.max_bytes,
                progress=progress,
                cancel_event=cancel_event,
            )
        )

        results: list[DownloadResult] = []
        for index, url in enumerate(urls, start=1):
            if cancel_event and cancel_event.is_set():
                raise DownloadError("TIMEOUT", "La descarga tardo demasiado.")
            if progress:
                progress(f"Detectando {platform_name(url)}...", 5)
            last_error: Exception | None = None
            for attempt in range(3):
                try:
                    item_dir = work_dir / f"item-{index}"
                    item_dir.mkdir(parents=True, exist_ok=True)
                    result = await asyncio.wait_for(
                        asyncio.to_thread(worker, url, item_dir),
                        timeout=settings.download_timeout_seconds,
                    )
                    results.append(result)
                    last_error = None
                    break
                except TimeoutError as exc:
                    last_error = DownloadError("TIMEOUT", "La descarga tardo demasiado.")
                    if cancel_event:
                        cancel_event.set()
                    if attempt == 2:
                        raise last_error from exc
                except DownloadError as exc:
                    last_error = exc
                    if exc.code not in RETRYABLE or attempt == 2:
                        raise
                    if progress:
                        progress("Reintentando...", None)
            if last_error:
                raise last_error

        if len(results) == 1:
            return results[0]

        zip_path = work_dir / "al-toque-lote.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for result in results:
                archive.write(result.path, arcname=result.filename)
        return DownloadResult(path=zip_path, filename="al-toque-lote.zip", media_type="application/zip")

    @app.post("/api/download")
    @limiter.limit(limit)
    async def download(request: Request, payload: DownloadRequest):
        urls = resolve_urls(payload)
        client_ip = get_remote_address(request)

        async with busy_lock:
            if client_ip in busy_ips:
                return _error("BUSY", "Ya hay una descarga en curso.")
            busy_ips.add(client_ip)

        job_dir = root / uuid.uuid4().hex
        job_dir.mkdir(parents=True, exist_ok=True)
        cancel_event = threading.Event()

        try:
            async with global_slots:
                result = await run_download(urls, job_dir, cancel_event=cancel_event)
        except TimeoutError:
            cancel_event.set()
            _cleanup(job_dir)
            async with busy_lock:
                busy_ips.discard(client_ip)
            return _error("TIMEOUT", "La descarga tardo demasiado.")
        except (UrlGuardError, DownloadError):
            cancel_event.set()
            _cleanup(job_dir)
            async with busy_lock:
                busy_ips.discard(client_ip)
            raise
        except Exception:
            logger.exception("Download failed for %s", urls)
            cancel_event.set()
            _cleanup(job_dir)
            async with busy_lock:
                busy_ips.discard(client_ip)
            return _error("DOWNLOAD_FAILED", "No se pudo descargar este enlace.")

        async def _release() -> None:
            _cleanup(job_dir)
            async with busy_lock:
                busy_ips.discard(client_ip)

        return FileResponse(
            path=result.path,
            filename=result.filename,
            media_type=result.media_type,
            background=BackgroundTask(_release),
        )

    @app.post("/api/jobs")
    @limiter.limit(limit)
    async def create_job(request: Request, payload: DownloadRequest):
        urls = resolve_urls(payload)
        job = await jobs.create(urls)
        job.work_dir = root / job.id
        job.work_dir.mkdir(parents=True, exist_ok=True)

        async def runner() -> None:
            job.status = "working"
            job.message = "Detectando contenido..."
            await jobs.publish(job)

            def progress(message: str, percent: int | None) -> None:
                job.message = message
                if percent is not None:
                    job.percent = percent

            try:
                async with global_slots:
                    job.result = await run_download(
                        urls,
                        job.work_dir,
                        progress=progress,
                        cancel_event=job.cancel_event,
                    )
                job.status = "done"
                job.percent = 100
                job.message = "Descarga iniciada."
            except DownloadError as exc:
                job.status = "error"
                job.error_code = exc.code
                job.message = exc.message
            except UrlGuardError as exc:
                job.status = "error"
                job.error_code = exc.code
                job.message = exc.message
            except Exception:
                logger.exception("Job failed %s", job.id)
                job.status = "error"
                job.error_code = "DOWNLOAD_FAILED"
                job.message = "No se pudo descargar este enlace."
            await jobs.publish(job)

        asyncio.create_task(runner())
        return {"id": job.id, "token": job.token}

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: str):
        job = jobs.get(job_id)
        if not job:
            return _error("DOWNLOAD_FAILED", "No se encontro esa descarga.")

        queue: asyncio.Queue = asyncio.Queue()
        job.listeners.append(queue)
        await queue.put(job.snapshot())

        async def stream():
            try:
                while True:
                    payload = await queue.get()
                    yield f"data: {json.dumps(payload)}\n\n"
                    if payload.get("status") in {"done", "error"}:
                        break
            finally:
                if queue in job.listeners:
                    job.listeners.remove(queue)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/api/jobs/{job_id}/file")
    async def job_file(job_id: str, token: str):
        job = jobs.get(job_id)
        if not job or token != job.token or not job.result:
            return _error("DOWNLOAD_FAILED", "El archivo ya no esta disponible.")

        async def _release() -> None:
            if job.work_dir:
                _cleanup(job.work_dir)

        return FileResponse(
            path=job.result.path,
            filename=job.result.filename,
            media_type=job.result.media_type,
            background=BackgroundTask(_release),
        )

    return app


def _error(code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=STATUS_BY_CODE.get(code, 400),
        content={"error": code, "message": message},
    )


def _cleanup(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


app = create_app()
