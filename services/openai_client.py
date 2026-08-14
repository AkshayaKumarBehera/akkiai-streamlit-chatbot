"""The only file that imports the `openai` package. Everything above this layer
speaks in terms of `services.llm_client.LLMClient` and never sees SDK types.
"""

from collections.abc import Iterator

import openai
from openai import OpenAI

from config.settings import Settings
from models.chat import Message, Role
from utils.exceptions import AuthenticationFailed, ProviderUnavailable, RateLimitExceeded
from utils.retry import with_provider_retry

# Transient failures worth retrying. Auth/validation errors are excluded on purpose —
# retrying a bad API key just burns time before failing the same way.
_TRANSIENT_ERRORS = (openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError)


class OpenAIChatClient:
    """Implements `LLMClient` against the OpenAI Responses API."""

    def __init__(self, settings: Settings) -> None:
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

    def complete(self, provider_input: list[dict[str, str]]) -> Message:
        try:
            response = self._create(provider_input)
        except openai.AuthenticationError as exc:
            raise AuthenticationFailed("OpenAI rejected the configured API key.") from exc
        except openai.RateLimitError as exc:
            raise RateLimitExceeded("OpenAI rate limit hit after retries were exhausted.") from exc
        except _TRANSIENT_ERRORS as exc:
            raise ProviderUnavailable("OpenAI was unreachable after retries were exhausted.") from exc
        return Message(role=Role.ASSISTANT, content=response.output_text)

    def stream(self, provider_input: list[dict[str, str]]) -> Iterator[str]:
        # Deliberately not retried: once a partial reply has started rendering in
        # the UI, silently restarting the stream would duplicate or garble output.
        try:
            events = self._client.responses.create(
                model=self._settings.model_name,
                input=provider_input,
                temperature=self._settings.temperature,
                stream=True,
            )
            for event in events:
                if event.type == "response.output_text.delta":
                    yield event.delta
                elif event.type == "response.error":
                    raise ProviderUnavailable(str(getattr(event, "error", event)))
        except openai.AuthenticationError as exc:
            raise AuthenticationFailed("OpenAI rejected the configured API key.") from exc
        except openai.RateLimitError as exc:
            raise RateLimitExceeded("OpenAI rate limit hit mid-stream.") from exc
        except _TRANSIENT_ERRORS as exc:
            raise ProviderUnavailable("OpenAI became unreachable mid-stream.") from exc

    def _create_impl(self, provider_input: list[dict[str, str]]):
        return self._client.responses.create(
            model=self._settings.model_name,
            input=provider_input,
            temperature=self._settings.temperature,
        )
