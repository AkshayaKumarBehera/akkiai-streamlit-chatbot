"""Orchestrates one conversational turn. Framework-agnostic — no Streamlit import
anywhere in this file, which is what makes it testable without a browser.
"""

import logging
from collections.abc import Iterator

from config.config import Config
from models.chat import ConversationManager, Message, Role
from services.conversation_store import ConversationStore
from services.llm_client import LLMClient
from utils.exceptions import InputTooLong, LLMError

logger = logging.getLogger(__name__)

_FALLBACK_REPLY = (
    "I couldn't reach the model provider just now. Please try again in a moment."
)


class ChatService:
    def __init__(self, llm_client: LLMClient, store: ConversationStore, settings: Config) -> None:
        self._llm_client = llm_client
        self._store = store
        self._settings = settings

    def send_message(self, user_text: str) -> Message:
        """Blocking variant: appends the user turn, calls the provider, appends
        the reply. On a provider failure, appends and returns a safe fallback
        message instead of raising — the caller never has to show a traceback
        in the chat UI. Each side of the turn is persisted via
        `store.append_message` as soon as it's known, not batched at the end.
        """
        state = self._prepare_turn(user_text)
        try:
            reply = self._llm_client.generate_response(state.to_provider_input(self._settings.max_history_turns))
            content, usage = reply.content, reply.usage
        except LLMError:
            logger.exception("LLM call failed; returning fallback reply")
            content, usage = _FALLBACK_REPLY, None
        persisted_reply = self._store.append_message(Role.ASSISTANT, content, usage)
        state.messages.append(persisted_reply)
        return persisted_reply

    def send_message_stream(self, user_text: str) -> Iterator[str]:
        """Streaming variant for `st.write_stream`. Yields text chunks, then
        persists the assembled reply once the generator is exhausted.
        """
        state = self._prepare_turn(user_text)
        chunks: list[str] = []
        try:
            for chunk in self._llm_client.generate_response_stream(state.to_provider_input(self._settings.max_history_turns)):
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
            usage = getattr(self._llm_client, "last_usage", None)
            persisted_reply = self._store.append_message(Role.ASSISTANT, content, usage)
            state.messages.append(persisted_reply)

    def _prepare_turn(self, user_text: str) -> ConversationManager:
        if len(user_text) > self._settings.max_input_chars:
            logger.warning(
                "Rejected user input: %d chars exceeds max_input_chars=%d",
                len(user_text),
                self._settings.max_input_chars,
            )
            raise InputTooLong(
                f"Message is {len(user_text)} characters; limit is {self._settings.max_input_chars}."
            )
        preview = user_text if len(user_text) <= 200 else f"{user_text[:200]}…"
        logger.info("User prompt (%d chars): %s", len(user_text), preview)
        state = self._store.load()
        persisted_user_message = self._store.append_message(Role.USER, user_text)
        state.messages.append(persisted_user_message)
        return state
