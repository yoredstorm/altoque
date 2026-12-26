from __future__ import annotations

import threading
from collections import defaultdict


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started = 0
        self.completed = 0
        self.failed = 0
        self.cancelled = 0
        self.bytes_served = 0
        self.worker_last_rss_mb = 0
        self.worker_peak_rss_mb = 0
        self.by_platform_ok: dict[str, int] = defaultdict(int)
        self.by_platform_fail: dict[str, int] = defaultdict(int)
        self.errors: dict[str, int] = defaultdict(int)

    def mark_started(self) -> None:
        with self._lock:
            self.started += 1

    def mark_completed(self, platform: str | None, size: int) -> None:
        with self._lock:
            self.completed += 1
            self.bytes_served += max(size, 0)
            if platform:
                self.by_platform_ok[platform] += 1

    def mark_failed(self, platform: str | None, code: str) -> None:
        with self._lock:
            self.failed += 1
            self.errors[code] += 1
            if platform:
                self.by_platform_fail[platform] += 1

    def mark_cancelled(self) -> None:
        with self._lock:
            self.cancelled += 1

    def record_worker_memory(self, peak_mb: float | None) -> None:
        if peak_mb is None:
            return
        value = int(round(peak_mb))
        with self._lock:
            self.worker_last_rss_mb = value
            if value > self.worker_peak_rss_mb:
                self.worker_peak_rss_mb = value

    def snapshot(self, active: int, queued: int) -> dict:
        with self._lock:
            return {
                "started": self.started,
                "completed": self.completed,
                "failed": self.failed,
                "cancelled": self.cancelled,
                "bytesServed": self.bytes_served,
                "active": active,
                "queued": queued,
                "workerLastRssMb": self.worker_last_rss_mb,
                "workerPeakRssMb": self.worker_peak_rss_mb,
                "platformsOk": dict(self.by_platform_ok),
                "platformsFail": dict(self.by_platform_fail),
                "errors": dict(self.errors),
            }


metrics = Metrics()
