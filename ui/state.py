"""Sole owner of st.session_state keys. Every other module in ui/ reads through
this file — never `st.session_state[...]` inline in a view.
"""

import uuid

import streamlit as st

from models.chat import ConversationManager, ConversationSummary, Message, Role
from services.conversation_repository import ConversationRepository
from services.conversation_store import ConversationStore

_ACTIVE_ID_KEY = "active_conversation_id"
_SESSION_ID_KEY = "session_id"


class SessionStateStore(ConversationStore):
    """The Streamlit-backed implementation of `services.conversation_store.ConversationStore`.

    Holds only a *pointer* — which conversation id is active in this browser
    tab — in `st.session_state`; the conversations themselves are persisted
    through a `ConversationRepository`, scoped to `user_id`. `user_id` comes
    from the authenticated session (`ui/auth_view.py`) at construction time,
    once per rerun — never re-derived from anything client-editable — so this
    store can only ever touch its own user's conversations. This is the one
    place in `ui/` that both imports Streamlit and satisfies a service-layer
    protocol — the seam that lets ChatService stay framework- and
    database-agnostic.
    """

    def __init__(self, repository: ConversationRepository, user_id: str, system_prompt: str) -> None:
        self._repository = repository
        self._user_id = user_id
        self._system_prompt = system_prompt

    def load(self) -> ConversationManager:
        conversation_id = st.session_state.get(_ACTIVE_ID_KEY)
        if conversation_id is not None:
            conversation = self._repository.load(self._user_id, conversation_id)
            if conversation is not None:
                return conversation
        return self.clear()

    def append_message(self, role: Role, content: str, usage: dict[str, int] | None = None) -> Message:
        conversation_id = st.session_state.get(_ACTIVE_ID_KEY)
        if conversation_id is None:
            self.clear()
            conversation_id = st.session_state[_ACTIVE_ID_KEY]
        return self._repository.append_message(self._user_id, conversation_id, role, content, usage)

    def clear(self) -> ConversationManager:
        conversation = self._repository.create(self._user_id, self._system_prompt)
        st.session_state[_ACTIVE_ID_KEY] = conversation.id
        return conversation

    def switch_to(self, conversation_id: str) -> ConversationManager:
        conversation = self._repository.load(self._user_id, conversation_id)
        if conversation is None:
            return self.clear()
        st.session_state[_ACTIVE_ID_KEY] = conversation_id
        return conversation

    def delete(self, conversation_id: str) -> None:
        self._repository.delete(self._user_id, conversation_id)
        if st.session_state.get(_ACTIVE_ID_KEY) == conversation_id:
            del st.session_state[_ACTIVE_ID_KEY]

    def list_summaries(self) -> list[ConversationSummary]:
        return self._repository.list_summaries(self._user_id)

    def search(self, query: str) -> list[ConversationSummary]:
        return self._repository.search(self._user_id, query)


def get_or_create_session_id() -> str:
    """Stable per-tab id for log correlation — survives reruns, not page reloads."""
    if _SESSION_ID_KEY not in st.session_state:
        st.session_state[_SESSION_ID_KEY] = uuid.uuid4().hex[:12]
    return st.session_state[_SESSION_ID_KEY]
