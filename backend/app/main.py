from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.background import BackgroundTask

from app.config import settings
from app.downloader import DownloadError, DownloadResult, download_media
from app.schemas import DownloadRequest
from app.url_guard import UrlGuardError, extract_and_validate_url

logger = logging.getLogger("altoque")

Downloader = Callable[[str, Path], DownloadResult]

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

    @app.post("/api/download")
    @limiter.limit(limit)
    async def download(request: Request, payload: DownloadRequest):
        url = extract_and_validate_url(payload.url)
        client_ip = get_remote_address(request)

        async with busy_lock:
            if client_ip in busy_ips:
                return _error("BUSY", "Ya hay una descarga en curso.")
            busy_ips.add(client_ip)

        job_dir = root / uuid.uuid4().hex
        job_dir.mkdir(parents=True, exist_ok=True)

        try:
            worker = downloader or (
                lambda media_url, dest: download_media(
                    media_url, dest, settings.max_bytes
                )
            )
            result = await asyncio.wait_for(
                asyncio.to_thread(worker, url, job_dir),
                timeout=settings.download_timeout_seconds,
            )
        except TimeoutError:
            _cleanup(job_dir)
            async with busy_lock:
                busy_ips.discard(client_ip)
            return _error("TIMEOUT", "La descarga tardo demasiado.")
        except (UrlGuardError, DownloadError):
            _cleanup(job_dir)
            async with busy_lock:
                busy_ips.discard(client_ip)
            raise
        except Exception:
            logger.exception("Download failed for %s", url)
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

    return app


def _error(code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=STATUS_BY_CODE.get(code, 400),
        content={"error": code, "message": message},
    )


def _cleanup(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


app = create_app()
