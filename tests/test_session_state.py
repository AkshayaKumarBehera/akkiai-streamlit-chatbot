"""SessionStateStore imports `streamlit` at module level (same as ui/state.py
itself), so this file needs the real `streamlit` package installed. Rather
than spin up a full Streamlit script run, `st.session_state` is monkeypatched
to a plain dict for the duration of each test — the standard, lightweight way
to unit-test Streamlit state logic; a dict supports every operation
`SessionStateStore` performs on it (`.get`, `[]`, `del`).
"""

import streamlit as st
import pytest

from models.chat import ConversationManager, ConversationSummary, Role
from ui.state import SessionStateStore, get_or_create_session_id

_USER_ID = "user-1"


class FakeConversationRepository:
    """In-memory stand-in satisfying `services.conversation_repository.ConversationRepository`."""

    def __init__(self) -> None:
        self._conversations: dict[str, ConversationManager] = {}
        self.deleted: list[str] = []

    def create(self, user_id: str, system_prompt: str) -> ConversationManager:
        conversation = ConversationManager.fresh(system_prompt)
        self._conversations[conversation.id] = conversation
        return conversation

    def load(self, user_id: str, conversation_id: str) -> ConversationManager | None:
        return self._conversations.get(conversation_id)

    def append_message(self, user_id, conversation_id, role, content, usage=None):
        conversation = self._conversations[conversation_id]
        return conversation.add_message(role, content, usage=usage)

    def delete(self, user_id: str, conversation_id: str) -> None:
        self._conversations.pop(conversation_id, None)
        self.deleted.append(conversation_id)

    def list_summaries(self, user_id: str) -> list[ConversationSummary]:
        return [
            ConversationSummary(id=c.id, title="t", created_at=0, updated_at=0, message_count=len(c.messages))
            for c in self._conversations.values()
        ]

    def search(self, user_id: str, query: str) -> list[ConversationSummary]:
        return [s for s in self.list_summaries(user_id) if query in s.title]


@pytest.fixture(autouse=True)
def _fake_session_state(monkeypatch):
    monkeypatch.setattr(st, "session_state", {})


@pytest.fixture
def repository() -> FakeConversationRepository:
    return FakeConversationRepository()


@pytest.fixture
def store(repository) -> SessionStateStore:
    return SessionStateStore(repository=repository, user_id=_USER_ID, system_prompt="sys")


def test_load_creates_a_fresh_conversation_on_first_access(store):
    conversation = store.load()

    assert conversation.messages == []
    assert conversation.system_prompt == "sys"


def test_load_returns_the_same_active_conversation_on_subsequent_calls(store):
    first = store.load()

    second = store.load()

    assert first.id == second.id


def test_append_message_persists_to_the_active_conversation(store):
    store.load()

    message = store.append_message(Role.USER, "hi")

    assert message.content == "hi"
    assert store.load().messages[-1].content == "hi"


def test_append_message_creates_a_conversation_if_none_is_active_yet(store):
    message = store.append_message(Role.USER, "hi")

    assert message.content == "hi"
    assert store.load().messages == [message]


def test_clear_starts_a_new_conversation_and_becomes_active(store):
    first = store.load()
    store.append_message(Role.USER, "hi")

    second = store.clear()

    assert second.id != first.id
    assert second.messages == []
    assert store.load().id == second.id


def test_switch_to_makes_an_existing_conversation_active(store):
    first = store.load()
    store.clear()

    switched = store.switch_to(first.id)

    assert switched.id == first.id
    assert store.load().id == first.id


def test_switch_to_falls_back_to_a_new_conversation_when_id_is_unknown(store):
    result = store.switch_to("does-not-exist")

    assert result.id != "does-not-exist"
    assert store.load().id == result.id


def test_delete_removes_conversation_and_resets_active_pointer_if_it_was_active(store, repository):
    active = store.load()

    store.delete(active.id)

    assert active.id in repository.deleted
    assert store.load().id != active.id


def test_delete_of_inactive_conversation_leaves_active_pointer_untouched(store, repository):
    active = store.load()
    other = repository.create(_USER_ID, "sys")

    store.delete(other.id)

    assert other.id in repository.deleted
    assert store.load().id == active.id


def test_list_summaries_and_search_are_scoped_through_to_the_repository(store, repository):
    repository.create(_USER_ID, "sys")
    repository.create(_USER_ID, "sys")

    assert len(store.list_summaries()) == 2
    assert store.search("t") == store.list_summaries()
    assert store.search("no-match") == []


def test_get_or_create_session_id_is_stable_across_calls():
    first = get_or_create_session_id()

    second = get_or_create_session_id()

    assert first == second


def test_get_or_create_session_id_differs_across_sessions(monkeypatch):
    first = get_or_create_session_id()

    monkeypatch.setattr(st, "session_state", {})  # simulate a new browser tab
    second = get_or_create_session_id()

    assert first != second
