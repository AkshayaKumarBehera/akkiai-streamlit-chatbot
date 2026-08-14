"""`configure_logging` mutates the *root* logger's handlers, which is global
process state — an autouse fixture snapshots and restores it around every
test in this file so these tests can't leak handlers into (or inherit stray
handlers from) the rest of the suite.
"""

import logging

import pytest

from utils.logger import (
    CorrelationIdFilter,
    RedactingFormatter,
    bind_correlation_id,
    configure_logging,
    get_session_logger,
)


@pytest.fixture(autouse=True)
def _isolated_root_logger():
    root = logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    root.handlers = []
    yield
    root.handlers = original_handlers
    root.setLevel(original_level)


def _make_record(message: str) -> logging.LogRecord:
    return logging.LogRecord("test", logging.INFO, __file__, 1, message, None, None)


def test_redacting_formatter_masks_api_keys():
    formatter = RedactingFormatter("%(message)s")

    formatted = formatter.format(_make_record("key is sk-abcdefghijklmno, keep it secret"))

    assert "sk-abcdefghijklmno" not in formatted
    assert "sk-***REDACTED***" in formatted


def test_redacting_formatter_leaves_non_key_text_untouched():
    formatter = RedactingFormatter("%(message)s")

    formatted = formatter.format(_make_record("hello world"))

    assert formatted == "hello world"


def test_correlation_id_filter_stamps_the_current_bound_value():
    bind_correlation_id("abc123")
    record = _make_record("hello")

    CorrelationIdFilter().filter(record)

    assert record.correlation_id == "abc123"


def test_correlation_id_defaults_to_placeholder_when_never_bound(monkeypatch):
    # Reset the contextvar to its un-bound default for this one test.
    import utils.logger as logger_module

    token = logger_module._correlation_id.set("-")
    try:
        record = _make_record("hello")
        CorrelationIdFilter().filter(record)
        assert record.correlation_id == "-"
    finally:
        logger_module._correlation_id.reset(token)


def test_configure_logging_attaches_console_and_file_handlers(tmp_path):
    log_file = tmp_path / "app.log"

    configure_logging(level=logging.INFO, log_file=str(log_file))

    assert len(logging.getLogger().handlers) == 2


def test_configure_logging_without_a_log_file_attaches_only_console_handler():
    configure_logging(level=logging.INFO, log_file=None)

    assert len(logging.getLogger().handlers) == 1


def test_configure_logging_is_idempotent_about_handlers(tmp_path):
    log_file = tmp_path / "app.log"
    configure_logging(level=logging.INFO, log_file=str(log_file))
    handler_count = len(logging.getLogger().handlers)

    configure_logging(level=logging.DEBUG, log_file=str(log_file))

    assert len(logging.getLogger().handlers) == handler_count


def test_configure_logging_updates_level_even_on_repeat_calls(tmp_path):
    log_file = tmp_path / "app.log"
    configure_logging(level=logging.INFO, log_file=str(log_file))

    configure_logging(level=logging.DEBUG, log_file=str(log_file))

    assert logging.getLogger().level == logging.DEBUG


def test_configure_logging_creates_the_log_file_and_parent_directories(tmp_path):
    log_file = tmp_path / "nested" / "dir" / "app.log"

    configure_logging(level=logging.INFO, log_file=str(log_file))
    logging.getLogger("test.logger").info("hello")

    assert log_file.exists()


def test_get_session_logger_returns_a_logger_with_the_given_name():
    logger = get_session_logger("my.module", "session-1")

    assert logger.name == "my.module"


def test_correlation_id_applies_to_every_logger_not_just_get_session_loggers(capsys):
    configure_logging(level=logging.INFO, log_file=None)
    get_session_logger(__name__, "session-99")

    # A totally unrelated logger — one that never went through
    # get_session_logger — should still be stamped, since the filter lives on
    # the handler, not on any one Logger instance.
    logging.getLogger("services.some_unrelated_module").info("hello from elsewhere")

    captured = capsys.readouterr()
    assert "session-99" in captured.out
    assert "hello from elsewhere" in captured.out
