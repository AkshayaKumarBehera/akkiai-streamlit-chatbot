"""Exponential backoff for transient provider errors — a decorator, not copy-pasted per call site."""

from collections.abc import Callable
from typing import TypeVar

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

T = TypeVar("T")


def with_provider_retry(
    *transient_exceptions: type[Exception],
    max_attempts: int = 3,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Retries only the exception types the caller names as transient.

    Auth/validation errors should never be passed here — retrying a bad API key
    just burns time before failing the same way.
    """
    return retry(
        reraise=True,
        stop=stop_after_attempt(max_attempts),
        wait=wait_random_exponential(multiplier=0.5, max=8),
        retry=retry_if_exception_type(transient_exceptions),
    )
