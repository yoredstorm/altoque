from __future__ import annotations

import os

from app import memory


def test_read_rss_mb_for_current_process():
    value = memory.read_rss_mb()
    if os.path.exists("/proc/self/status"):
        assert value is not None and value > 0
    else:
        assert value is None or value > 0


def test_process_tree_rss_includes_current_process():
    if not os.path.exists("/proc/self/status"):
        return
    own = memory.read_rss_mb()
    tree = memory.process_tree_rss_mb(os.getpid())
    assert own is not None and tree is not None
    assert tree >= own
