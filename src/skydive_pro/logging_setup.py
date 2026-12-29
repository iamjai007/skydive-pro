"""Diagnostic file logging & safe pythonw.exe stdout/stderr handling."""

from __future__ import annotations

import faulthandler
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import get_app_data_dir

_LOGGER: logging.Logger | None = None


def setup_logging() -> logging.Logger:
    """Configure rotating file log (never stores secrets) and guard pythonw None streams."""
    global _LOGGER
    if _LOGGER is not None:
        return _LOGGER

    log_dir: Path = get_app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "skydive.log"

    # Under pythonw.exe, sys.stdout and sys.stderr are None — redirect safely to log file.
    if sys.stdout is None:
        sys.stdout = open(log_path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(log_path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115

    logger = logging.getLogger("skydive_pro")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)

    try:
        faulthandler.enable(file=sys.stderr, all_threads=False)
    except Exception:
        pass

    def _excepthook(exc_type, exc_value, exc_tb) -> None:
        logger.exception("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))

    sys.excepthook = _excepthook
    _LOGGER = logger
    logger.info("Skydive Pro logging initialized (%s)", log_path)
    return logger
