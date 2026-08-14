"""Persistence contract for the *active* conversation ChatService works with,
plus the multi-conversation history browser (`ui/sidebar.py`) — one protocol,
since both are satisfied by the same concrete object. No Streamlit import:
the concrete implementation is `ui.state.SessionStateStore`, which is what
lets ChatService depend on the abstraction without ever knowing
`st.session_state` (or Postgres) exists. `ChatService` itself only calls
`load`/`append_message`/`clear`; the rest exist for the sidebar.
"""

from typing import Protocol

from models.chat import ConversationManager, ConversationSummary, Message, Role


class ConversationStore(Protocol):
    def load(self) -> ConversationManager:
        """Returns the active conversation, creating a fresh one on first access."""
        ...

    def append_message(self, role: Role, content: str, usage: dict[str, int] | None = None) -> Message:
        """Persists one message to the active conversation and returns it.

        Called once per side per turn (user, then assistant) rather than
        batched at the end — so a crash mid-turn never loses a message that
        was already sent.
        """
        ...

    def clear(self) -> ConversationManager:
        """Starts a new conversation as the active one. The previous one is
        not deleted — it stays available via `list_summaries`/`switch_to`."""
        ...

    def switch_to(self, conversation_id: str) -> ConversationManager:
        """Makes an existing conversation the active one — 'continue an old chat'."""
        ...

    def delete(self, conversation_id: str) -> None:
        """Permanently removes a conversation. If it was active, a fresh one
        becomes active."""
        ...

    def list_summaries(self) -> list[ConversationSummary]:
        """All conversations, most recently updated first."""
        ...

    def search(self, query: str) -> list[ConversationSummary]:
        """Conversations whose title or any message matches `query`."""
        ...
