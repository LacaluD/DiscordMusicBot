# pylint: disable=inconsistent-return-statements

"""Main logger module"""

from __future__ import annotations

import logging
import sys
import traceback
from typing import TYPE_CHECKING

from loguru import logger

if TYPE_CHECKING:
    from loguru import Logger

from src.utils.constants import LOG_DIR_PATH, LOG_FILE_PATH


class InterceptHandler(logging.Handler):
    """Redirect standard logging records into Loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        """Forward a standard logging record to Loguru with mapped level metadata."""
        # Setting log level of loguru
        level: str | int
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        # Using opt(depth) to save right name of the function
        logger.opt(depth=6, exception=record.exc_info).log(level, record.getMessage())


class MainLogger:
    """Main project logger"""

    def __init__(self) -> None:
        """Initialize logger wrapper state."""
        self.logger = logger
        # self.log = log

    def ensure_log_path_exists(self) -> None:
        """Get root path for logs dir and check if they are exists"""
        LOG_DIR_PATH.mkdir(parents=True, exist_ok=True)
        LOG_FILE_PATH.touch(exist_ok=True)

    def get_format(self, colorize: bool) -> str:
        """Format logs"""
        if colorize:
            return (
                "<green>[{time:YYYY-MM-DD HH:mm:ss}]</green> "
                "<level>[{level: <8}]</level> "
                "<cyan>{name}</cyan>:<yellow>{function}</yellow>:<white>{line}</white> - "
                "<level>{message}</level>"
            )

        return (
            "[{time:YYYY-MM-DD HH:mm:ss}] "
            "[{level: <8}] "
            "{name}:{function}:{line} - {message}"
        )

    def init_logger(self) -> Logger:
        """Initialize logger with file and console handlers"""
        self.logger.remove()
        self.ensure_log_path_exists()

        # Logs to file
        self.logger.add(
            str(LOG_FILE_PATH),
            rotation="2 weeks",
            retention="30 days",
            compression="zip",
            enqueue=True,
            level="DEBUG",
            format=self.get_format(colorize=False),
        )

        # Logs to console
        self.logger.add(
            sys.stderr,
            level="INFO",  # INFO, WARNING, ERROR, CRITICAL
            colorize=True,
            format=self.get_format(colorize=True),
        )

        # Interception of the standart logging
        logging.basicConfig(handlers=[InterceptHandler()], level=0)
        # Clearing discord.py handlers, so interception will be working successfully
        for name in ("discord", "discord.client", "discord.gateway"):
            logging.getLogger(name).handlers = []
            logging.getLogger(name).propagate = True  # Sending to root

        self.logger.success("Logger was initialized successfully")
        return self.logger


# Function to format exception in short form
def format_exception_short(exc: Exception, limit: int = 1) -> str:
    """Return a short exception info showing last `limit` frames.

    Filename will be shown relative to the current working directory when possible
    (e.g. "../SalesNotificatorBot/src/scheduler.py").
    """
    tb = exc.__traceback__
    if not tb:
        return f"{type(exc).__name__}: {exc}"

    extracted = traceback.extract_tb(tb)
    if not extracted:
        return f"{type(exc).__name__}: {exc}"

    # Take last `limit` frames
    frames = extracted[-limit:] if limit <= len(extracted) else extracted

    frame_texts = []
    from pathlib import Path

    cwd = Path.cwd()
    for fr in frames:
        filename = fr.filename
        # Make filename relative to cwd for shorter output when possible
        try:
            rel = Path(filename).relative_to(cwd)
            # prefix with .. to indicate relative path up from cwd
            filename_display = str(Path("..") / rel)
        except Exception:
            filename_display = filename

        lineno = fr.lineno
        func = fr.name
        line = fr.line.strip() if fr.line else ""
        frame_texts.append(
            f'"{filename_display}", line {lineno}, in {func}\n    {line}'
        )

    return "\n".join(frame_texts) + f"\n{type(exc).__name__}: {exc}"


def log_exception_short(
    exc: Exception, prefix: str = "", level: str = "error", limit: int = 1
) -> None:
    """Log a short one-line/multi-line representation of an exception.

    - exc: exception instance
    - prefix: optional leading message shown before exception info (empty by default)
    - level: logger level to use ("error", "warning", "info", ...)
    - limit: how many traceback frames to include (default 1)
    """
    try:
        body = format_exception_short(exc, limit=limit)
        text = f"{prefix}: {body}" if prefix else body
        # Use selected log level
        log_method = getattr(logger, level, None)
        if not log_method:
            logger.error(text)
        else:
            log_method(text)
    except Exception as e:  # pragma: no cover - very defensive
        logger.error(f"Failed to log exception short: {e}")
