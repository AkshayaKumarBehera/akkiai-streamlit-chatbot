"""Persistence contract for a conversation. No Streamlit import — that lives in the adapter.

The concrete Streamlit-backed implementation is `ui.state.SessionStateStore`, which
implements this protocol. Keeping the interface here (not in ui/) is what lets
ChatService depend on the abstraction without ever knowing st.session_state exists.
"""

from typing import Protocol

from models.chat import ConversationState


class ConversationStore(Protocol):
    def load(self) -> ConversationState:
        """Returns the current conversation, creating a fresh one on first access."""
        ...

    def save(self, state: ConversationState) -> None:
        """Persists the conversation after a turn completes."""
        ...

    def clear(self) -> ConversationState:
        """Replaces the conversation with a fresh instance and returns it."""
        ...
