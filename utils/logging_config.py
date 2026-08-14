"""Structured logging with a per-session correlation id, secrets redacted at the formatter."""

import logging
import re
import sys

_API_KEY_PATTERN = re.compile(r"sk-[A-Za-z0-9]{10,}")
_REDACTED = "sk-***REDACTED***"


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return _API_KEY_PATTERN.sub(_REDACTED, formatted)


class CorrelationIdFilter(logging.Filter):
    def __init__(self, correlation_id: str) -> None:
        super().__init__()
        self.correlation_id = correlation_id

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = self.correlation_id
        return True


def configure_logging(level: int = logging.INFO) -> None:
    """Idempotent: safe to call on every Streamlit rerun without duplicating handlers."""
    root = logging.getLogger()
    if root.handlers:
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        RedactingFormatter(
            "%(asctime)s | %(levelname)-8s | %(correlation_id)s | %(name)s | %(message)s"
        )
    )
    root.addHandler(handler)
    root.setLevel(level)


def get_session_logger(name: str, correlation_id: str) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.addFilter(CorrelationIdFilter(correlation_id))
    return logger
