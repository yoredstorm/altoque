from __future__ import annotations

import asyncio
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from app.downloader import DownloadResult


@dataclass
class Job:
    id: str
    urls: list[str]
    token: str
    status: str = "queued"
    message: str = "En cola..."
    percent: int | None = 0
    error_code: str | None = None
    result: DownloadResult | None = None
    work_dir: Path | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    listeners: list[asyncio.Queue] = field(default_factory=list)

    def snapshot(self) -> dict:
        payload = {
            "id": self.id,
            "status": self.status,
            "message": self.message,
            "percent": self.percent,
        }
        if self.error_code:
            payload["error"] = self.error_code
        if self.result:
            payload["filename"] = self.result.filename
            payload["mediaType"] = self.result.media_type
        return payload


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = asyncio.Lock()

    async def create(self, urls: list[str]) -> Job:
        job = Job(id=uuid.uuid4().hex, urls=urls, token=uuid.uuid4().hex)
        async with self._lock:
            self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    async def publish(self, job: Job) -> None:
        snapshot = job.snapshot()
        for queue in list(job.listeners):
            await queue.put(snapshot)
