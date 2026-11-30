# -*- coding: utf-8 -*-
"""
TorahNotesOCR - Application Logging System
Logs events, batch OCR progress, and diagnostics to the resolved app data directory
(honoring OHR_HAKSAV_DATA_DIR and custom_data_dir), with safe stdout-only fallback
for read-only / Docker / container environments.
"""

import os
import sys
import logging
from logging.handlers import RotatingFileHandler

from core.resources import get_app_data_dir


def _resolve_log_dir() -> str:
    try:
        return get_app_data_dir()
    except Exception:
        return os.path.join(os.path.expanduser("~"), ".ohr_haksav")


LOG_DIR = _resolve_log_dir()
LOG_PATH = os.path.join(LOG_DIR, "app.log")


def _stdout_only_requested() -> bool:
    return os.environ.get("OHR_HAKSAV_LOG_STDOUT_ONLY", "").strip().lower() in ("1", "true", "yes")


def setup_logger(name: str = "OhrHaKsav") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    file_handler_added = False
    if not _stdout_only_requested():
        try:
            log_dir = _resolve_log_dir()
            log_path = os.path.join(log_dir, "app.log")
            os.makedirs(log_dir, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
            )
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
            file_handler_added = True
        except Exception:
            # Read-only filesystem / restricted container: fall back to StreamHandler only
            pass

    if sys.stdout and (not getattr(sys, "frozen", False) or not file_handler_added):
        try:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setFormatter(formatter)
            logger.addHandler(console_handler)
        except Exception:
            pass

    return logger


log = setup_logger()
