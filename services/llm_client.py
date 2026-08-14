"""The only contract ChatService is allowed to know about a model provider."""

from collections.abc import Iterator
from typing import Protocol

from models.chat import Message


class LLMClient(Protocol):
    """Implement this against any provider — ChatService never imports a concrete class."""

    def complete(self, provider_input: list[dict[str, str]]) -> Message:
        """Blocking call, full reply returned as one Message."""
        ...

    def stream(self, provider_input: list[dict[str, str]]) -> Iterator[str]:
        """Yields text chunks as they arrive; caller assembles the final Message."""
        ...
