"""Exponential backoff for transient provider errors — a decorator, not copy-pasted per call site."""

import logging
from collections.abc import Callable
from typing import TypeVar

from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")


def with_provider_retry(
    *transient_exceptions: type[Exception],
    max_attempts: int = 3,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Retries only the exception types the caller names as transient.

    Auth/validation errors should never be passed here — retrying a bad API key
    just burns time before failing the same way. Each retry is logged at
    WARNING before the backoff sleep, so repeated transient failures are
    visible without needing to reproduce them.
    """
    return retry(
        reraise=True,
        stop=stop_after_attempt(max_attempts),
        wait=wait_random_exponential(multiplier=0.5, max=8),
        retry=retry_if_exception_type(transient_exceptions),
        before_sleep=before_sleep_log(logger, logging.WARNING),
    )
