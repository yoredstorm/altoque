"""Periodic check of public extractors using authorized sample URLs."""

from __future__ import annotations

import os
import sys

import httpx

API = os.environ.get("ALTOQUE_API", "http://127.0.0.1:8000")
SAMPLES = [
    item.strip()
    for item in os.environ.get("ALTOQUE_SAMPLE_URLS", "").split(",")
    if item.strip()
]


def main() -> int:
    if not SAMPLES:
        print("Define ALTOQUE_SAMPLE_URLS with authorized public links.")
        return 1

    failed = 0
    for url in SAMPLES:
        try:
            response = httpx.post(f"{API}/api/download", json={"url": url}, timeout=90)
            ok = response.status_code == 200
            host = url.split("/")[2] if "://" in url else "enlace"
            print(f"{'OK' if ok else 'FAIL'} {response.status_code} {host}")
            failed += 0 if ok else 1
        except Exception as exc:
            print(f"FAIL {url} {exc}")
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
