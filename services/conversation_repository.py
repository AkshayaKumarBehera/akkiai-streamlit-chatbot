"""Persistence contract for conversations, keyed by id and scoped to an owning
user — no notion of a 'current' conversation, that's `ConversationStore`'s job
(ui/state.py). Every method takes `user_id` explicitly rather than the
repository tracking "the current user": `user_id` always comes from the
authenticated session (`ui/auth_view.py`), never from client-editable input,
so scoping every query by it is what keeps one user from ever reading,
listing, or deleting another user's conversations. No Streamlit import: the
concrete implementation is
`services.postgres_conversation_repository.PostgresConversationRepository`.
"""

from typing import Protocol

from models.chat import ConversationManager, ConversationSummary, Message, Role


class ConversationRepository(Protocol):
    def create(self, user_id: str, system_prompt: str) -> ConversationManager:
        """Persists and returns a brand-new, empty conversation owned by `user_id`."""
        ...

    def load(self, user_id: str, conversation_id: str) -> ConversationManager | None:
        """Full conversation by id, or None if it doesn't exist *for this user*."""
        ...

    def append_message(
        self,
        user_id: str,
        conversation_id: str,
        role: Role,
        content: str,
        usage: dict[str, int] | None = None,
    ) -> Message:
        """Persists one message and returns it."""
        ...

    def delete(self, user_id: str, conversation_id: str) -> None:
        """Permanently removes a conversation and its messages."""
        ...

    def list_summaries(self, user_id: str) -> list[ConversationSummary]:
        """This user's conversations, most recently updated first."""
        ...

    def search(self, user_id: str, query: str) -> list[ConversationSummary]:
        """This user's conversations whose title or any message matches `query`."""
        ...
