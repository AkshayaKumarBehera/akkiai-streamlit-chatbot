"""Adapter tested against a mocked SDK response for both success and each mapped
error type. Constructs real `openai`/`httpx` exception objects (not fakes) so the
except-clause mapping in OpenAIChatClient is exercised faithfully — requires
`openai` and `httpx` installed, same as the app itself.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import openai
import pytest

from config.settings import Settings
from services.openai_client import OpenAIChatClient
from utils.exceptions import AuthenticationFailed, ProviderUnavailable, RateLimitExceeded


def _settings(max_retries: int = 2) -> Settings:
    return Settings(
        openai_api_key="test-key",
        model_name="gpt-4.1",
        max_retries=max_retries,
        request_timeout_seconds=1.0,
    )


def _fake_response(status_code: int) -> httpx.Response:
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    return httpx.Response(status_code=status_code, request=request)


@pytest.fixture
def client() -> OpenAIChatClient:
    chat_client = OpenAIChatClient(settings=_settings())
    chat_client._client.responses = MagicMock()
    return chat_client


def test_complete_maps_output_text_to_assistant_message(client):
    client._client.responses.create = MagicMock(return_value=SimpleNamespace(output_text="hi there"))

    reply = client.complete([{"role": "user", "content": "hi"}])

    assert reply.content == "hi there"


def test_complete_maps_authentication_error_and_does_not_retry(client):
    error = openai.AuthenticationError("bad key", response=_fake_response(401), body=None)
    client._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(AuthenticationFailed):
        client.complete([{"role": "user", "content": "hi"}])

    assert client._client.responses.create.call_count == 1


def test_complete_maps_rate_limit_error(client):
    error = openai.RateLimitError("slow down", response=_fake_response(429), body=None)
    client._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(RateLimitExceeded):
        client.complete([{"role": "user", "content": "hi"}])


def test_complete_retries_transient_errors_up_to_max_retries(client):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    error = openai.APIConnectionError(request=request)
    client._client.responses.create = MagicMock(side_effect=error)

    with pytest.raises(ProviderUnavailable):
        client.complete([{"role": "user", "content": "hi"}])

    # settings.max_retries=2 in _settings() — the wrapped `_create` reads it per-instance.
    assert client._client.responses.create.call_count == 2


def test_complete_succeeds_after_one_transient_error(client):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    error = openai.APIConnectionError(request=request)
    success = SimpleNamespace(output_text="recovered")
    client._client.responses.create = MagicMock(side_effect=[error, success])

    reply = client.complete([{"role": "user", "content": "hi"}])

    assert reply.content == "recovered"
    assert client._client.responses.create.call_count == 2
