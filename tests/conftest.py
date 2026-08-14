"""Shared fixtures. ChatService is tested against fakes here — zero network calls."""

from collections.abc import Iterator

import pytest

from config.settings import Settings
from models.chat import ConversationState, Message, Role
from services.conversation_store import ConversationStore
from services.llm_client import LLMClient
from utils.exceptions import LLMError


class FakeLLMClient(LLMClient):
    """Obeys the exact contract `OpenAIChatClient` does — LSP: either is a drop-in."""

    def __init__(self, reply: str = "fake reply", *, raise_error: LLMError | None = None) -> None:
        self.reply = reply
        self.raise_error = raise_error
        self.received_inputs: list[list[dict[str, str]]] = []

    def complete(self, provider_input: list[dict[str, str]]) -> Message:
        self.received_inputs.append(provider_input)
        if self.raise_error:
            raise self.raise_error
        return Message(role=Role.ASSISTANT, content=self.reply)

    def stream(self, provider_input: list[dict[str, str]]) -> Iterator[str]:
        self.received_inputs.append(provider_input)
        if self.raise_error:
            raise self.raise_error
        for chunk in self.reply.split(" "):
            yield chunk + " "


class InMemoryConversationStore(ConversationStore):
    def __init__(self, system_prompt: str = "You are a test assistant.") -> None:
        self._system_prompt = system_prompt
        self._state: ConversationState | None = None

    def load(self) -> ConversationState:
        if self._state is None:
            self._state = ConversationState.fresh(self._system_prompt)
        return self._state

    def save(self, state: ConversationState) -> None:
        self._state = state

    def clear(self) -> ConversationState:
        self._state = ConversationState.fresh(self._system_prompt)
        return self._state


@pytest.fixture
def settings() -> Settings:
    return Settings(
        openai_api_key="test-key",
        model_name="gpt-4.1",
        max_history_turns=10,
        max_input_chars=100,
        temperature=0.7,
        request_timeout_seconds=5.0,
        max_retries=2,
    )


@pytest.fixture
def store() -> InMemoryConversationStore:
    return InMemoryConversationStore()
