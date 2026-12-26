from __future__ import annotations

import logging
import sys
import textwrap
from pathlib import Path

from fastapi.testclient import TestClient

from app.downloader import DownloadError
from app.main import create_app
from app import worker

TIKTOK_URL = "https://www.tiktok.com/@scout/video/7212345678901234567"


def test_configure_logging_is_idempotent_and_formats_records():
    from app.logging_config import configure_logging

    logger = logging.getLogger("altoque")
    old_handlers = list(logger.handlers)
    old_level = logger.level
    old_propagate = logger.propagate
    try:
        logger.handlers[:] = []
        configure_logging()
        configure_logging()
        assert len(logger.handlers) == 1
        assert logger.propagate is False
        fmt = logger.handlers[0].formatter._fmt
        assert "%(asctime)s" in fmt
        assert "%(name)s" in fmt
        assert "%(message)s" in fmt
    finally:
        logger.handlers[:] = old_handlers
        logger.setLevel(old_level)
        logger.propagate = old_propagate


def test_run_worker_logs_download_error_chain(tmp_path: Path, monkeypatch, altoque_logs):
    def fake_download(url, dest, max_bytes, progress=None, cancel_event=None):
        try:
            raise RuntimeError("ERROR: Sign in to confirm you're not a bot")
        except RuntimeError as exc:
            raise DownloadError("PLATFORM_BLOCKED", "bloqueado") from exc

    monkeypatch.setattr(worker, "download_media", fake_download)
    worker.run_worker(TIKTOK_URL, tmp_path, 10, lambda _event: None)

    assert any(
        "worker.error" in record.getMessage()
        and "PLATFORM_BLOCKED" in record.getMessage()
        and "not a bot" in record.getMessage()
        for record in altoque_logs.records
    )


def test_run_worker_logs_unexpected_exception_with_traceback(tmp_path: Path, monkeypatch, altoque_logs):
    def fake_download(url, dest, max_bytes, progress=None, cancel_event=None):
        raise RuntimeError("unexpected boom")

    monkeypatch.setattr(worker, "download_media", fake_download)
    worker.run_worker(TIKTOK_URL, tmp_path, 10, lambda _event: None)

    errors = [record for record in altoque_logs.records if record.exc_info]
    assert errors
    assert any("worker.unexpected_error" in record.getMessage() for record in errors)
    assert any("unexpected boom" in str(record.exc_info[1]) for record in errors)


async def test_runner_logs_context_and_worker_stderr_on_failure(tmp_path: Path, altoque_logs):
    from app import runner

    script = tmp_path / "failing_worker.py"
    script.write_text(
        textwrap.dedent(
            """
            import json, sys
            print("DETAIL: Sign in to confirm you're not a bot", file=sys.stderr, flush=True)
            print(json.dumps({"type": "error", "code": "PLATFORM_BLOCKED", "message": "bloqueado"}), flush=True)
            sys.exit(1)
            """
        ),
        encoding="utf-8",
    )
    try:
        await runner.run_worker_download(
            TIKTOK_URL,
            tmp_path / "work",
            100,
            timeout_seconds=10,
            command=[sys.executable, "-u", str(script)],
            memory_limit_mb=0,
            context="job-abc123",
        )
    except DownloadError as exc:
        assert exc.code == "PLATFORM_BLOCKED"
    else:
        raise AssertionError("expected DownloadError")

    messages = [record.getMessage() for record in altoque_logs.records]
    assert any(
        "job-abc123" in message and "PLATFORM_BLOCKED" in message and "not a bot" in message
        for message in messages
    )


def test_job_failure_logs_job_id_code_and_worker_detail(tmp_path: Path, altoque_logs):
    script = tmp_path / "failing_worker.py"
    script.write_text(
        textwrap.dedent(
            """
            import json, sys
            print("DETAIL: video unavailable detail", file=sys.stderr, flush=True)
            print(json.dumps({"type": "error", "code": "DOWNLOAD_FAILED", "message": "No se pudo"}), flush=True)
            sys.exit(1)
            """
        ),
        encoding="utf-8",
    )
    app = create_app(
        download_root=tmp_path / "root",
        rate_limit="100/minute",
        dns_check=False,
        worker_command=[sys.executable, "-u", str(script)],
    )
    with TestClient(app) as client:
        created = client.post("/api/jobs", json={"url": TIKTOK_URL})
        job_id = created.json()["id"]
        token = created.json()["token"]
        with client.stream(
            "GET", f"/api/jobs/{job_id}/events", params={"token": token}
        ) as events:
            body = "".join(events.iter_text())
        assert "FAILED" in body

    messages = [record.getMessage() for record in altoque_logs.records]
    assert any(job_id in message and "DOWNLOAD_FAILED" in message for message in messages)
    assert any("video unavailable detail" in message for message in messages)
