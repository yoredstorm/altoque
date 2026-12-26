from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from app.downloader import DownloadArtifact, DownloadError, DownloadResult
from app.memory import process_tree_rss_mb

logger = logging.getLogger("altoque.runner")

ProgressFn = Callable[[str, int | None], None]
MemoryFn = Callable[[float | None], None]

POLL_INTERVAL_SECONDS = 0.15
MEMORY_CHECK_INTERVAL_SECONDS = 0.25


def default_worker_command() -> list[str]:
    return [sys.executable, "-u", "-m", "app.worker"]


def _worker_env() -> dict[str, str]:
    env = os.environ.copy()
    backend_dir = str(Path(__file__).resolve().parent.parent)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = f"{backend_dir}{os.pathsep}{existing}" if existing else backend_dir
    return env


async def run_worker_download(
    url: str,
    dest: Path,
    max_bytes: int,
    *,
    timeout_seconds: float,
    progress: ProgressFn | None = None,
    cancel_event: threading.Event | None = None,
    command: Sequence[str] | None = None,
    memory_limit_mb: int = 0,
    on_memory: MemoryFn | None = None,
    context: str = "-",
    mode: str = "auto",
    retry_indices: list[int] | None = None,
) -> DownloadResult:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    cmd = list(command) if command else default_worker_command()
    log_path = dest / ".worker.log"
    log_handle = log_path.open("wb")
    platform_kwargs: dict = {}
    if os.name == "nt":
        platform_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        platform_kwargs["start_new_session"] = True

    peak_rss = 0.0
    observed_memory = False
    proc: asyncio.subprocess.Process | None = None
    try:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                url,
                str(dest),
                str(max_bytes),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=log_handle,
                env={**_worker_env(), "ALTOQUE_MODE": mode, "ALTOQUE_RETRY": json.dumps(retry_indices)},
                **platform_kwargs,
            )
        except OSError as exc:
            logger.exception("worker.spawn_failed context=%s", context)
            raise DownloadError("DOWNLOAD_FAILED", "No se pudo iniciar la descarga.") from exc

        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(timeout_seconds, 0.1)
        last_memory_check = 0.0
        result_payload: dict | None = None
        error_payload: dict | None = None
        assert proc.stdout is not None

        while True:
            if cancel_event and cancel_event.is_set():
                logger.info("worker.cancelled context=%s", context)
                await _kill_process_tree(proc)
                raise DownloadError("CANCELLED", "La descarga se cancelo.")
            now = loop.time()
            if now >= deadline:
                logger.warning(
                    "worker.timeout context=%s timeout_s=%.1f",
                    context,
                    timeout_seconds,
                )
                await _kill_process_tree(proc)
                raise DownloadError("TIMEOUT", "La descarga tardo demasiado.")
            if memory_limit_mb and now - last_memory_check >= MEMORY_CHECK_INTERVAL_SECONDS:
                last_memory_check = now
                rss = process_tree_rss_mb(proc.pid)
                if rss is not None:
                    observed_memory = True
                    peak_rss = max(peak_rss, rss)
                    if rss > memory_limit_mb:
                        logger.error(
                            "worker.memory_limit context=%s rss_mb=%.1f limit_mb=%d",
                            context,
                            rss,
                            memory_limit_mb,
                        )
                        await _kill_process_tree(proc)
                        raise DownloadError(
                            "RESOURCE_LIMIT",
                            "La descarga consumio demasiada memoria.",
                        )
            try:
                line = await asyncio.wait_for(proc.stdout.readline(), timeout=POLL_INTERVAL_SECONDS)
            except TimeoutError:
                continue
            if not line:
                break
            payload = _parse_payload(line)
            if not payload:
                continue
            kind = payload.get("type")
            if kind == "progress":
                if progress:
                    percent = payload.get("percent")
                    progress(
                        str(payload.get("message") or ""),
                        percent if isinstance(percent, int) else None,
                    )
            elif kind == "result":
                result_payload = payload
            elif kind == "error":
                error_payload = payload

        if proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except TimeoutError:
                logger.warning(
                    "worker.timeout context=%s timeout_s=%.1f",
                    context,
                    timeout_seconds,
                )
                await _kill_process_tree(proc)
                raise DownloadError("TIMEOUT", "La descarga tardo demasiado.") from None

        log_handle.close()
        detail = _tail_oneline(log_path)
        if error_payload:
            code = str(error_payload.get("code") or "DOWNLOAD_FAILED")
            message = str(error_payload.get("message") or "No se pudo descargar este enlace.")
            logger.warning(
                "worker.failed context=%s code=%s message=%s detail=%s",
                context,
                code,
                message,
                detail,
            )
            raise DownloadError(code, message)
        if result_payload:
            if "WARNING" in detail or "ERROR" in detail:
                logger.warning("worker.warnings context=%s detail=%s", context, detail)
            elif detail:
                logger.debug("worker.log context=%s detail=%s", context, detail)
            return _result_from_payload(result_payload, dest)
        logger.error(
            "worker.crashed context=%s returncode=%s detail=%s",
            context,
            proc.returncode,
            detail,
        )
        raise DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.")
    except asyncio.CancelledError:
        logger.warning("worker.cancelled_by_parent context=%s", context)
        if proc is not None:
            await _kill_process_tree(proc)
        raise
    finally:
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(Exception):
                await _kill_process_tree(proc)
        log_handle.close()
        if observed_memory:
            logger.info(
                "worker.memory context=%s peak_rss_mb=%.1f",
                context,
                peak_rss,
            )
            if on_memory is not None:
                with contextlib.suppress(Exception):
                    on_memory(peak_rss)


def _parse_payload(line: bytes) -> dict | None:
    try:
        payload = json.loads(line.decode("utf-8", "replace"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _optional_count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0:
        return None
    return value


def _validated_path(raw_path: object, root: Path) -> Path:
    try:
        path = Path(str(raw_path or "")).resolve()
    except (OSError, ValueError) as exc:
        raise DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.") from exc
    if not path.is_relative_to(root) or not path.is_file():
        raise DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.")
    return path


def _result_from_payload(payload: dict, dest: Path) -> DownloadResult:
    try:
        root = dest.resolve()
    except OSError as exc:
        raise DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.") from exc
    partial = bool(payload.get("partial"))
    note = payload.get("note")
    note_text = str(note) if note is not None else None
    files_recovered = _optional_count(payload.get("files_recovered"))
    files_total = _optional_count(payload.get("files_total"))
    raw_files = payload.get("files")
    if isinstance(raw_files, list) and raw_files:
        artifacts: list[DownloadArtifact] = []
        for item in raw_files:
            if not isinstance(item, dict):
                raise DownloadError("DOWNLOAD_FAILED", "No se pudo descargar este enlace.")
            path = _validated_path(item.get("path"), root)
            artifacts.append(
                DownloadArtifact(
                    path=path,
                    filename=str(item.get("filename") or path.name),
                    media_type=str(item.get("media_type") or "application/octet-stream"),
                )
            )
        first = artifacts[0]
        return DownloadResult(
            path=first.path,
            filename=first.filename,
            media_type=first.media_type,
            partial=partial,
            note=note_text,
            files=artifacts if len(artifacts) > 1 else [],
            files_recovered=files_recovered,
            files_total=files_total,
            missing=payload.get("missing", []),
        )

    result_path = _validated_path(payload.get("path"), root)
    filename = str(payload.get("filename") or result_path.name)
    media_type = str(payload.get("media_type") or "application/octet-stream")
    return DownloadResult(
        path=result_path,
        filename=filename,
        media_type=media_type,
        partial=partial,
        note=note_text,
        files_recovered=files_recovered,
        files_total=files_total,
        missing=payload.get("missing", []),
    )


async def _kill_process_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    try:
        if os.name == "nt":
            await _taskkill_tree(proc.pid)
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
    except Exception:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), timeout=2)


async def _taskkill_tree(pid: int) -> None:
    try:
        killer = await asyncio.create_subprocess_exec(
            "taskkill",
            "/F",
            "/T",
            "/PID",
            str(pid),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        await asyncio.wait_for(killer.wait(), timeout=5)
    except (OSError, TimeoutError):
        pass


def _tail_oneline(path: Path, limit: int = 4000) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    text = data[-limit:].decode("utf-8", "replace").strip()
    return " | ".join(line.strip() for line in text.splitlines() if line.strip())
