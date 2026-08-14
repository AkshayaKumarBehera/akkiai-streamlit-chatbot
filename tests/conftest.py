"""Shared fixtures. ChatService is tested against fakes here — zero network calls."""

from collections.abc import Iterator

import pytest

from config.config import Config
from models.chat import ConversationManager, Message, Role
from models.user import AuthRecord, User
from services.auth_repository import AuthRepository
from services.conversation_store import ConversationStore
from services.llm_client import LLMClient
from utils.exceptions import LLMError, UsernameTaken


class FakeLLMClient(LLMClient):
    """Obeys the exact contract `OpenAIService` does — LSP: either is a drop-in."""

    def __init__(
        self,
        reply: str = "fake reply",
        *,
        raise_error: LLMError | None = None,
        usage: dict[str, int] | None = None,
    ) -> None:
        self.reply = reply
        self.raise_error = raise_error
        self.received_inputs: list[list[dict[str, str]]] = []
        # Doubles as both the canned usage to attach to blocking replies and,
        # for streaming, the value `generate_response_stream` would have set
        # by the time the caller reads it after the stream completes.
        self.last_usage: dict[str, int] | None = usage

    def generate_response(self, messages: list[dict[str, str]]) -> Message:
        self.received_inputs.append(messages)
        if self.raise_error:
            raise self.raise_error
        return Message(role=Role.ASSISTANT, content=self.reply, usage=self.last_usage)

    def generate_response_stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        self.received_inputs.append(messages)
        if self.raise_error:
            raise self.raise_error
        for chunk in self.reply.split(" "):
            yield chunk + " "


class InMemoryConversationStore(ConversationStore):
    """Satisfies the subset of `ConversationStore` that `ChatService` actually
    calls (load/append_message/clear) — no history browser here, since no test
    exercises the sidebar's multi-conversation methods.
    """

    def __init__(self, system_prompt: str = "You are a test assistant.") -> None:
        self._system_prompt = system_prompt
        self._state: ConversationManager | None = None

    def load(self) -> ConversationManager:
        if self._state is None:
            self._state = ConversationManager.fresh(self._system_prompt)
        return self._state

    def append_message(self, role: Role, content: str, usage: dict[str, int] | None = None) -> Message:
        return self.load().add_message(role, content, usage=usage)

    def clear(self) -> ConversationManager:
        self._state = ConversationManager.fresh(self._system_prompt)
        return self._state


class FakeAuthRepository(AuthRepository):
    """In-memory stand-in for `PostgresAuthRepository` — zero network calls,
    same contract `AuthService` is tested against either way.
    """

    def __init__(self) -> None:
        self._users: dict[str, User] = {}
        self._password_hashes: dict[str, str] = {}
        self._failed_attempts: dict[str, int] = {}
        self._locked_until: dict[str, float | None] = {}

    def create_user(self, username: str, password_hash: str) -> User:
        if username in self._users:
            raise UsernameTaken(f"Username {username!r} is already taken.")
        user = User(username=username)
        self._users[username] = user
        self._password_hashes[username] = password_hash
        self._failed_attempts[username] = 0
        self._locked_until[username] = None
        return user

    def find_by_username(self, username: str) -> AuthRecord | None:
        if username not in self._users:
            return None
        return AuthRecord(
            user=self._users[username],
            password_hash=self._password_hashes[username],
            failed_attempts=self._failed_attempts[username],
            locked_until=self._locked_until[username],
        )

    def record_failed_login(self, username: str, failed_attempts: int, locked_until: float | None) -> None:
        self._failed_attempts[username] = failed_attempts
        self._locked_until[username] = locked_until

    def reset_failed_logins(self, username: str) -> None:
        self._failed_attempts[username] = 0
        self._locked_until[username] = None


@pytest.fixture
def settings() -> Config:
    return Config(
        openai_api_key="test-key",
        openai_model="gpt-4.1",
        max_history_turns=10,
        max_input_chars=100,
        temperature=0.7,
        request_timeout_seconds=5.0,
        max_retries=2,
    )


@pytest.fixture
def store() -> InMemoryConversationStore:
    return InMemoryConversationStore()
