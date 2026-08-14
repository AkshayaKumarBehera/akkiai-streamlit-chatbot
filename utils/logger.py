"""Structured logging: console + rotating file, secrets redacted, one correlation
id per Streamlit session stamped onto every record from every module.
"""

import contextvars
import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_API_KEY_PATTERN = re.compile(r"sk-[A-Za-z0-9]{10,}")
_REDACTED = "sk-***REDACTED***"

_correlation_id: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="-")


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return _API_KEY_PATTERN.sub(_REDACTED, formatted)


class CorrelationIdFilter(logging.Filter):
    """Stamps every record with the current session's correlation id.

    Attached to each Handler (not to individual Logger instances) so it applies
    to every logger in the app — services/*.py and utils/*.py included, not just
    whichever logger happens to be the one `get_session_logger` was called on.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = _correlation_id.get()
        return True


def bind_correlation_id(correlation_id: str) -> None:
    """Call once per Streamlit script run so every log line emitted during that
    run is tagged, regardless of which module's logger produced it."""
    _correlation_id.set(correlation_id)


def configure_logging(level: int = logging.INFO, log_file: str | Path | None = "logs/app.log") -> None:
    """Idempotent: handlers are attached once per process, even across Streamlit
    reruns. `level` is applied on every call, so it can be adjusted per-run from
    config; `log_file` only takes effect on the first call, since that's when the
    file handler is created.
    """
    root = logging.getLogger()
    root.setLevel(level)
    if root.handlers:
        return

    formatter = RedactingFormatter(
        "%(asctime)s | %(levelname)-8s | %(correlation_id)s | %(name)s | %(message)s"
    )
    correlation_filter = CorrelationIdFilter()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(correlation_filter)
    root.addHandler(console_handler)

    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(path, maxBytes=5_000_000, backupCount=3)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(correlation_filter)
        root.addHandler(file_handler)


def get_session_logger(name: str, correlation_id: str) -> logging.Logger:
    bind_correlation_id(correlation_id)
    return logging.getLogger(name)
