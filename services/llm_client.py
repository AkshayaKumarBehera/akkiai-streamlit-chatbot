"""The only contract ChatService is allowed to know about a model provider."""

from collections.abc import Iterator
from typing import Protocol

from models.chat import Message


class LLMClient(Protocol):
    """Implement this against any provider — ChatService never imports a concrete class."""

    #: Set by `generate_response_stream` once the stream completes, if the
    #: provider reported token usage. `ChatService` reads it after exhausting
    #: the stream, since a generator can't yield chunks and a final usage
    #: value through the same channel.
    last_usage: dict[str, int] | None

    def generate_response(self, messages: list[dict[str, str]]) -> Message:
        """Blocking call, full reply returned as one Message."""
        ...

    def generate_response_stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        """Yields text chunks as they arrive; caller assembles the final Message."""
        ...
