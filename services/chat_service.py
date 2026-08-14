"""Orchestrates one conversational turn. Framework-agnostic — no Streamlit import
anywhere in this file, which is what makes it testable without a browser.
"""

import logging
from collections.abc import Iterator

from config.settings import Settings
from models.chat import ConversationState, Message, Role
from services.conversation_store import ConversationStore
from services.llm_client import LLMClient
from utils.exceptions import InputTooLong, LLMError

logger = logging.getLogger(__name__)

_FALLBACK_REPLY = (
    "I couldn't reach the model provider just now. Please try again in a moment."
)


class ChatService:
    def __init__(self, llm_client: LLMClient, store: ConversationStore, settings: Settings) -> None:
        self._llm_client = llm_client
        self._store = store
        self._settings = settings

    def send_message(self, user_text: str) -> Message:
        """Blocking variant: appends the user turn, calls the provider, appends and
        returns the reply. On a provider failure, appends and returns a safe
        fallback message instead of raising — the caller never has to show a
        traceback in the chat UI.
        """
        state = self._prepare_turn(user_text)
        try:
            reply = self._llm_client.complete(state.to_provider_input(self._settings.max_history_turns))
        except LLMError:
            logger.exception("LLM call failed; returning fallback reply")
            reply = Message(role=Role.ASSISTANT, content=_FALLBACK_REPLY)
        state.messages.append(reply)
        self._store.save(state)
        return reply

    def send_message_stream(self, user_text: str) -> Iterator[str]:
        """Streaming variant for `st.write_stream`. Yields text chunks, then saves
        the assembled reply to the store once the generator is exhausted.
        """
        state = self._prepare_turn(user_text)
        chunks: list[str] = []
        try:
            for chunk in self._llm_client.stream(state.to_provider_input(self._settings.max_history_turns)):
                chunks.append(chunk)
                yield chunk
        except LLMError:
            logger.exception("LLM stream failed; falling back")
            fallback = _FALLBACK_REPLY if not chunks else ""
            if fallback:
                yield fallback
            chunks = [fallback] if fallback else chunks
        finally:
            content = "".join(chunks) or _FALLBACK_REPLY
            state.messages.append(Message(role=Role.ASSISTANT, content=content))
            self._store.save(state)

    def _prepare_turn(self, user_text: str) -> ConversationState:
        if len(user_text) > self._settings.max_input_chars:
            raise InputTooLong(
                f"Message is {len(user_text)} characters; limit is {self._settings.max_input_chars}."
            )
        state = self._store.load()
        state.add(Role.USER, user_text)
        return state
