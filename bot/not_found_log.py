"""Лог невдалих запитів (logs/not_found.log): лише час і текст запиту, без даних користувача."""

from __future__ import annotations

import logging
from pathlib import Path

_LOGGER_NAME = "not_found"


def setup_not_found_logger(log_dir: Path) -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(log_dir / "not_found.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s\t%(message)s", "%Y-%m-%d %H:%M:%S"))
        logger.addHandler(handler)
    return logger


def log_not_found(query: str) -> None:
    clean = " ".join(query.split())[:200]
    if clean:
        logging.getLogger(_LOGGER_NAME).info(clean)
