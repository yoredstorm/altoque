from __future__ import annotations

import logging
import os
import sys


def configure_logging() -> logging.Logger:
    level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logger = logging.getLogger("altoque")
    logger.setLevel(level)
    logger.propagate = False

    handler = next(
        (item for item in logger.handlers if getattr(item, "_altoque_handler", False)),
        None,
    )
    if handler is None:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
        )
        setattr(handler, "_altoque_handler", True)
        logger.addHandler(handler)
    handler.setLevel(level)
    return logger
