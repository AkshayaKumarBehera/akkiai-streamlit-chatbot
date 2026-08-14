"""Adapter tested against a mocked SDK response for both the blocking and
streaming paths, success and each mapped error type. Constructs real
`openai`/`httpx` exception objects (not fakes) so the except-clause mapping in
OpenAIService is exercised faithfully — requires `openai` and `httpx`
installed, same as the app itself.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import openai
import pytest

from config.config import Config
from services.openai_service import OpenAIService
from utils.exceptions import AuthenticationFailed, ProviderUnavailable, RateLimitExceeded


def _settings(max_retries: int = 2) -> Config:
    return Config(
        openai_api_key="test-key",
        openai_model="gpt-4.1",
        max_retries=max_retries,
        request_timeout_seconds=1.0,
    )


def _fake_response(status_code: int) -> httpx.Response:
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    return httpx.Response(status_code=status_code, request=request)


@pytest.fixture
def service() -> OpenAIService:
    openai_service = OpenAIService(settings=_settings())
    openai_service._client.responses = MagicMock()
    return openai_service


def test_generate_response_maps_output_text_to_assistant_message(service):
    service._client.responses.create = MagicMock(return_value=SimpleNamespace(output_text="hi there"))

    reply = service.generate_response([{"role": "user", "content": "hi"}])

    assert reply.content == "hi there"


def test_generate_response_maps_authentication_error_and_does_not_retry(service):
    error = openai.AuthenticationError("bad key", response=_fake_response(401), body=None)
    service._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(AuthenticationFailed):
        service.generate_response([{"role": "user", "content": "hi"}])

    assert service._client.responses.create.call_count == 1


def test_generate_response_maps_rate_limit_error(service):
    error = openai.RateLimitError("slow down", response=_fake_response(429), body=None)
    service._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(RateLimitExceeded):
        service.generate_response([{"role": "user", "content": "hi"}])


def test_generate_response_retries_transient_errors_up_to_max_retries(service):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    error = openai.APIConnectionError(request=request)
    service._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(ProviderUnavailable):
        service.generate_response([{"role": "user", "content": "hi"}])

    # settings.max_retries=2 in _settings() — the wrapped `_create` reads it per-instance.
    assert service._client.responses.create.call_count == 2


def test_generate_response_succeeds_after_one_transient_error(service):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    error = openai.APIConnectionError(request=request)
    success = SimpleNamespace(output_text="recovered")
    service._client.responses.create = MagicMock(side_effect=[error, success])

    reply = service.generate_response([{"role": "user", "content": "hi"}])

    assert reply.content == "recovered"
    assert service._client.responses.create.call_count == 2


def test_generate_response_attaches_token_usage_when_the_sdk_returns_it(service):
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, total_tokens=15)
    service._client.responses.create = MagicMock(
        return_value=SimpleNamespace(output_text="hi there", usage=usage)
    )

    reply = service.generate_response([{"role": "user", "content": "hi"}])

    assert reply.usage == {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}


def test_generate_response_usage_is_none_when_the_sdk_omits_it(service):
    service._client.responses.create = MagicMock(return_value=SimpleNamespace(output_text="hi there"))

    reply = service.generate_response([{"role": "user", "content": "hi"}])

    assert reply.usage is None


def _stream_event(event_type: str, **kwargs) -> SimpleNamespace:
    return SimpleNamespace(type=event_type, **kwargs)


def test_generate_response_stream_yields_deltas_in_order(service):
    events = [
        _stream_event("response.output_text.delta", delta="Hel"),
        _stream_event("response.output_text.delta", delta="lo"),
    ]
    service._client.responses.create = MagicMock(return_value=iter(events))

    chunks = list(service.generate_response_stream([{"role": "user", "content": "hi"}]))

    assert "".join(chunks) == "Hello"


def test_generate_response_stream_sets_last_usage_from_the_completed_event(service):
    usage = SimpleNamespace(input_tokens=5, output_tokens=3, total_tokens=8)
    events = [
        _stream_event("response.output_text.delta", delta="hi"),
        _stream_event("response.completed", response=SimpleNamespace(usage=usage)),
    ]
    service._client.responses.create = MagicMock(return_value=iter(events))

    list(service.generate_response_stream([{"role": "user", "content": "hi"}]))

    assert service.last_usage == {"input_tokens": 5, "output_tokens": 3, "total_tokens": 8}


def test_generate_response_stream_resets_last_usage_on_every_call(service):
    usage = SimpleNamespace(input_tokens=1, output_tokens=1, total_tokens=2)
    service._client.responses.create = MagicMock(
        return_value=iter([_stream_event("response.completed", response=SimpleNamespace(usage=usage))])
    )
    list(service.generate_response_stream([{"role": "user", "content": "hi"}]))
    assert service.last_usage is not None

    service._client.responses.create = MagicMock(return_value=iter([]))
    list(service.generate_response_stream([{"role": "user", "content": "hi"}]))

    assert service.last_usage is None


def test_generate_response_stream_raises_provider_unavailable_on_error_event(service):
    events = [_stream_event("response.error", error="boom")]
    service._client.responses.create = MagicMock(return_value=iter(events))

    with pytest.raises(ProviderUnavailable):
        list(service.generate_response_stream([{"role": "user", "content": "hi"}]))


def test_generate_response_stream_maps_authentication_error(service):
    error = openai.AuthenticationError("bad key", response=_fake_response(401), body=None)
    service._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(AuthenticationFailed):
        list(service.generate_response_stream([{"role": "user", "content": "hi"}]))


def test_generate_response_stream_maps_rate_limit_error(service):
    error = openai.RateLimitError("slow down", response=_fake_response(429), body=None)
    service._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(RateLimitExceeded):
        list(service.generate_response_stream([{"role": "user", "content": "hi"}]))


def test_generate_response_stream_maps_transient_error(service):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    error = openai.APIConnectionError(request=request)
    service._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(ProviderUnavailable):
        list(service.generate_response_stream([{"role": "user", "content": "hi"}]))


def test_generate_response_stream_is_not_retried_on_transient_error(service):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    error = openai.APIConnectionError(request=request)
    service._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(ProviderUnavailable):
        list(service.generate_response_stream([{"role": "user", "content": "hi"}]))

    # Unlike generate_response, streaming is deliberately not wrapped in retry —
    # restarting mid-stream would duplicate already-rendered output.
    assert service._client.responses.create.call_count == 1
