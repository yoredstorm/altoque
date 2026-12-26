from __future__ import annotations

import os
from pathlib import Path


def read_rss_mb(pid: int | None = None) -> float | None:
    target = os.getpid() if pid is None else pid
    try:
        status = Path(f"/proc/{target}/status").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    return int(parts[1]) / 1024
                except ValueError:
                    return None
    return None


def process_tree_rss_mb(pid: int) -> float | None:
    if not Path("/proc").is_dir():
        return None
    total = 0.0
    seen: set[int] = set()
    stack = [pid]
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        rss = read_rss_mb(current)
        if rss is not None:
            total += rss
        try:
            children = Path(f"/proc/{current}/task/{current}/children").read_text().split()
        except OSError:
            children = []
        for child in children:
            try:
                stack.append(int(child))
            except ValueError:
                continue
    return total if total > 0 else None
