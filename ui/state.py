"""Sole owner of st.session_state keys. Every other module in ui/ reads through
this file — never `st.session_state[...]` inline in a view.
"""

import uuid

import streamlit as st

from models.chat import ConversationState
from services.conversation_store import ConversationStore

_CONVERSATION_KEY = "conversation"
_SESSION_ID_KEY = "session_id"


class SessionStateStore(ConversationStore):
    """The Streamlit-backed implementation of `services.conversation_store.ConversationStore`.

    This is the one place in `ui/` that both imports Streamlit and satisfies a
    service-layer protocol — the seam that lets ChatService stay framework-agnostic.
    """

    def __init__(self, system_prompt: str) -> None:
        self._system_prompt = system_prompt

    def load(self) -> ConversationState:
        if _CONVERSATION_KEY not in st.session_state:
            st.session_state[_CONVERSATION_KEY] = ConversationState.fresh(self._system_prompt)
        return st.session_state[_CONVERSATION_KEY]

    def save(self, state: ConversationState) -> None:
        st.session_state[_CONVERSATION_KEY] = state

    def clear(self) -> ConversationState:
        fresh = ConversationState.fresh(self._system_prompt)
        st.session_state[_CONVERSATION_KEY] = fresh
        return fresh


def get_or_create_session_id() -> str:
    """Stable per-tab id for log correlation — survives reruns, not page reloads."""
    if _SESSION_ID_KEY not in st.session_state:
        st.session_state[_SESSION_ID_KEY] = uuid.uuid4().hex[:12]
    return st.session_state[_SESSION_ID_KEY]
