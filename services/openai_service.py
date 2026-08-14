"""The only file that imports the `openai` package. Everything above this layer
speaks in terms of `services.llm_client.LLMClient` and never sees SDK types.
"""

import logging
import time
from collections.abc import Iterator

import openai
from openai import OpenAI

from config.config import Config
from models.chat import Message, Role
from utils.exceptions import AuthenticationFailed, ProviderUnavailable, RateLimitExceeded
from utils.retry import with_provider_retry

logger = logging.getLogger(__name__)

# Transient failures worth retrying. Auth/validation errors are excluded on purpose —
# retrying a bad API key just burns time before failing the same way.
_TRANSIENT_ERRORS = (openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError)


def _usage_dict(usage: object) -> dict[str, int] | None:
    """Normalizes the SDK's usage object into a plain dict, or None if absent."""
    if usage is None:
        return None
    return {
        "input_tokens": getattr(usage, "input_tokens", 0),
        "output_tokens": getattr(usage, "output_tokens", 0),
        "total_tokens": getattr(usage, "total_tokens", 0),
    }


class OpenAIService:
    """Implements `LLMClient` against the OpenAI Responses API."""

    def __init__(self, settings: Config) -> None:
        self._settings = settings
        self._client = OpenAI(
            api_key=settings.openai_api_key,
            timeout=settings.request_timeout_seconds,
        )
        # Wrapped per-instance (not decorated on the class) so `max_attempts`
        # actually reads from `settings.max_retries` instead of a hardcoded constant.
        self._create = with_provider_retry(*_TRANSIENT_ERRORS, max_attempts=settings.max_retries)(
            self._create_impl
        )
        # Set by `generate_response_stream` when the terminal `response.completed`
        # event arrives — generators can't easily hand back structured data
        # alongside yielded chunks, so this is the pragmatic side-channel
        # `ChatService` reads after exhausting the stream.
        self.last_usage: dict[str, int] | None = None

    def generate_response(self, messages: list[dict[str, str]]) -> Message:
        """Blocking call: sends `messages` to the Responses API, returns the full reply."""
        logger.info("Request start: model=%s messages=%d", self._settings.openai_model, len(messages))
        start = time.monotonic()
        try:
            response = self._create(messages)
        except openai.AuthenticationError as exc:
            logger.error("Request failed after %.2fs: authentication rejected", time.monotonic() - start)
            raise AuthenticationFailed("OpenAI rejected the configured API key.") from exc
        except openai.RateLimitError as exc:
            logger.error("Request failed after %.2fs: rate limit exceeded", time.monotonic() - start)
            raise RateLimitExceeded("OpenAI rate limit hit after retries were exhausted.") from exc
        except _TRANSIENT_ERRORS as exc:
            logger.error("Request failed after %.2fs: provider unavailable", time.monotonic() - start)
            raise ProviderUnavailable("OpenAI was unreachable after retries were exhausted.") from exc
        elapsed = time.monotonic() - start
        usage = _usage_dict(getattr(response, "usage", None))
        logger.info(
            "Request finish: elapsed=%.2fs output_chars=%d input_tokens=%s output_tokens=%s total_tokens=%s",
            elapsed,
            len(response.output_text),
            usage.get("input_tokens", "n/a") if usage else "n/a",
            usage.get("output_tokens", "n/a") if usage else "n/a",
            usage.get("total_tokens", "n/a") if usage else "n/a",
        )
        return Message(role=Role.ASSISTANT, content=response.output_text, usage=usage)

    def generate_response_stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        """Streaming call: yields text chunks as they arrive.

        Deliberately not retried: once a partial reply has started rendering in
        the UI, silently restarting the stream would duplicate or garble output.
        """
        logger.info("Stream start: model=%s messages=%d", self._settings.openai_model, len(messages))
        start = time.monotonic()
        # Reset so a failure before `response.completed` never leaves a stale
        # value from a previous call for ChatService to pick up.
        self.last_usage = None
        try:
            events = self._client.responses.create(
                model=self._settings.openai_model,
                input=messages,
                temperature=self._settings.temperature,
                max_output_tokens=self._settings.max_tokens,
                stream=True,
            )
            for event in events:
                if event.type == "response.output_text.delta":
                    yield event.delta
                elif event.type == "response.completed":
                    self.last_usage = _usage_dict(getattr(getattr(event, "response", None), "usage", None))
                    logger.info(
                        "Stream finish: elapsed=%.2fs input_tokens=%s output_tokens=%s total_tokens=%s",
                        time.monotonic() - start,
                        self.last_usage.get("input_tokens", "n/a") if self.last_usage else "n/a",
                        self.last_usage.get("output_tokens", "n/a") if self.last_usage else "n/a",
                        self.last_usage.get("total_tokens", "n/a") if self.last_usage else "n/a",
                    )
                elif event.type == "response.error":
                    raise ProviderUnavailable(str(getattr(event, "error", event)))
        except openai.AuthenticationError as exc:
            logger.error("Stream failed after %.2fs: authentication rejected", time.monotonic() - start)
            raise AuthenticationFailed("OpenAI rejected the configured API key.") from exc
        except openai.RateLimitError as exc:
            logger.error("Stream failed after %.2fs: rate limit exceeded", time.monotonic() - start)
            raise RateLimitExceeded("OpenAI rate limit hit mid-stream.") from exc
        except _TRANSIENT_ERRORS as exc:
            logger.error("Stream failed after %.2fs: provider unavailable", time.monotonic() - start)
            raise ProviderUnavailable("OpenAI became unreachable mid-stream.") from exc

    def _create_impl(self, messages: list[dict[str, str]]):
        return self._client.responses.create(
            model=self._settings.openai_model,
            input=messages,
            temperature=self._settings.temperature,
            max_output_tokens=self._settings.max_tokens,
        )
