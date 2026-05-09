"""Structured logging with Rich."""

from __future__ import annotations

import logging
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler


def setup_logging(
    log_file: str | Path | None = None, level: int = logging.INFO
) -> logging.Logger:
    """Configure structured logging with Rich console + optional file output."""
    logger = logging.getLogger("scrape_engine")
    logger.setLevel(level)
    logger.handlers.clear()

    # Rich console handler
    console_handler = RichHandler(
        console=Console(stderr=True),
        show_path=False,
        markup=True,
    )
    console_handler.setLevel(level)
    logger.addHandler(console_handler)

    # File handler
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        logger.addHandler(file_handler)

    return logger
