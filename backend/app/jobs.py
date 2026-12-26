from __future__ import annotations

import asyncio
import hmac
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from app.downloader import DownloadResult

QUEUED = "QUEUED"
ANALYZING = "ANALYZING"
DOWNLOADING = "DOWNLOADING"
PROCESSING = "PROCESSING"
PACKAGING = "PACKAGING"
READY = "READY"
FAILED = "FAILED"
CANCELLED = "CANCELLED"
EXPIRED = "EXPIRED"

TERMINAL = {READY, FAILED, CANCELLED, EXPIRED}
ACTIVE = {QUEUED, ANALYZING, DOWNLOADING, PROCESSING, PACKAGING}


@dataclass
class Job:
    id: str
    urls: list[str]
    token: str
    request_id: str
    client_id: str
    client_ip: str = ""
    queue_position: int | None = None
    status: str = QUEUED
    message: str = "En cola..."
    percent: int | None = 0
    error_code: str | None = None
    result: DownloadResult | None = None
    posters: dict[int, str] = field(default_factory=dict)
    handoff: bool = False
    transfer_key: str | None = None
    transfer_until: float = 0
    served_files: set[int] = field(default_factory=set)
    work_dir: Path | None = None
    platform: str | None = None
    content_type: str | None = None
    items_processed: int = 0
    items_total: int = 0
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    updated_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    expires_at: float = 0
    cancel_event: threading.Event = field(default_factory=threading.Event)
    listeners: list[asyncio.Queue] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    last_publish_at: float = 0

    def touch(self) -> None:
        self.updated_at = time.time()

    def snapshot(self) -> dict:
        payload = {
            "id": self.id,
            "status": self.status,
            "message": self.message,
            "percent": self.percent,
            "itemsProcessed": self.items_processed,
            "itemsTotal": self.items_total,
            "platform": self.platform,
            "contentType": self.content_type,
        }
        if self.status == QUEUED and self.queue_position:
            payload["queuePosition"] = self.queue_position
        if self.error_code:
            payload["error"] = self.error_code
        if self.result:
            artifacts = self.result.artifacts()
            sizes = [
                artifact.path.stat().st_size if artifact.path.exists() else 0
                for artifact in artifacts
            ]
            payload["filename"] = self.result.filename
            payload["mediaType"] = self.result.media_type
            payload["size"] = sum(sizes)
            if self.posters:
                payload["posters"] = self.posters
            if self.result.missing:
                payload["missing"] = self.result.missing
            payload["partial"] = bool(self.result.partial)
            if (
                self.result.files_recovered is not None
                and self.result.files_total is not None
                and self.result.files_total > 0
            ):
                payload["filesRecovered"] = self.result.files_recovered
                payload["filesTotal"] = self.result.files_total
            if len(artifacts) > 1:
                payload["files"] = [
                    {
                        "index": index,
                        "filename": artifact.filename,
                        "mediaType": artifact.media_type,
                        "size": sizes[index - 1],
                    }
                    for index, artifact in enumerate(artifacts, start=1)
                ]
        return payload

    def matches_token(self, token: str | None) -> bool:
        if not token:
            return False
        return hmac.compare_digest(self.token, token)


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._idempotency: dict[str, str] = {}
        self._lock = asyncio.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def create(
        self,
        urls: list[str],
        request_id: str,
        client_id: str,
        ttl_seconds: int,
        client_ip: str = "",
    ) -> tuple[Job, bool]:
        async with self._lock:
            existing_id = self._idempotency.get(request_id)
            if existing_id:
                existing = self._jobs.get(existing_id)
                if existing and existing.status not in {EXPIRED}:
                    return existing, False

            job = Job(
                id=uuid.uuid4().hex,
                urls=urls,
                token=secrets.token_urlsafe(24),
                request_id=request_id,
                client_id=client_id,
                client_ip=client_ip or client_id,
                expires_at=time.time() + ttl_seconds,
            )
            self._jobs[job.id] = job
            self._idempotency[request_id] = job.id
            return job, True

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def active_count(self) -> int:
        return sum(1 for job in self._jobs.values() if job.status in ACTIVE)

    def queued_count(self) -> int:
        return sum(1 for job in self._jobs.values() if job.status == QUEUED)

    def client_active_count(self, client_id: str) -> int:
        return sum(
            1
            for job in self._jobs.values()
            if job.client_id == client_id and job.status in ACTIVE
        )

    def ip_active_count(self, client_ip: str) -> int:
        return sum(
            1
            for job in self._jobs.values()
            if job.client_ip == client_ip and job.status in ACTIVE
        )

    def refresh_queue_positions(self) -> list[Job]:
        queued = sorted(
            (job for job in self._jobs.values() if job.status == QUEUED),
            key=lambda job: job.created_at,
        )
        changed: list[Job] = []
        for index, job in enumerate(queued, start=1):
            if job.queue_position != index:
                job.queue_position = index
                changed.append(job)
        for job in self._jobs.values():
            if job.status != QUEUED and job.queue_position is not None:
                job.queue_position = None
                changed.append(job)
        return changed

    async def publish(self, job: Job, force: bool = False) -> None:
        now = time.time()
        if not force and now - job.last_publish_at < 0.2 and job.status not in TERMINAL:
            return
        job.last_publish_at = now
        job.touch()
        snapshot = job.snapshot()
        if not job.history or job.history[-1] != snapshot:
            job.history.append(snapshot)
            if len(job.history) > 40:
                job.history = job.history[-40:]
        for queue in list(job.listeners):
            await queue.put(snapshot)

    def publish_threadsafe(self, job: Job, force: bool = False) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(self.publish(job, force=force), loop)

    async def expire_stale(self, ttl_seconds: int, queued_ttl_seconds: int | None = None) -> list[Job]:
        now = time.time()
        expired: list[Job] = []
        queue_ttl = queued_ttl_seconds if queued_ttl_seconds is not None else ttl_seconds
        async with self._lock:
            for job in list(self._jobs.values()):
                if job.status == QUEUED:
                    deadline = job.created_at + queue_ttl
                else:
                    deadline = job.expires_at or (job.created_at + ttl_seconds)
                if job.status in TERMINAL and now > deadline:
                    job.status = EXPIRED
                    job.message = "La descarga expiro."
                    job.error_code = "EXPIRED"
                    job.finished_at = now
                    expired.append(job)
                elif job.status in ACTIVE and now > deadline:
                    job.cancel_event.set()
                    job.status = EXPIRED
                    job.message = "La descarga expiro."
                    job.error_code = "EXPIRED"
                    job.finished_at = now
                    expired.append(job)
        for job in expired:
            await self.publish(job, force=True)
        return expired

    async def drop(self, job_id: str) -> None:
        async with self._lock:
            job = self._jobs.pop(job_id, None)
            if job:
                self._idempotency.pop(job.request_id, None)
