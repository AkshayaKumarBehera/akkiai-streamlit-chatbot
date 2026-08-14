"""Renders history and streams the live reply. The only UI module that talks to ChatService."""

import streamlit as st

from config.settings import Settings
from services.chat_service import ChatService
from services.conversation_store import ConversationStore
from utils.exceptions import InputTooLong


def render_chat(chat_service: ChatService, store: ConversationStore, settings: Settings) -> None:
    state = store.load()
    for message in state.messages:
        with st.chat_message(message.role.value):
            st.markdown(message.content)

    # `max_chars` enforces the limit in the widget itself; ChatService re-checks
    # it too (services/chat_service.py) as a boundary guard, not a duplicated UX.
    user_text = st.chat_input("Ask a question…", max_chars=settings.max_input_chars)
    if not user_text:
        return

    with st.chat_message("user"):
        st.markdown(user_text)

    with st.chat_message("assistant"):
        try:
            st.write_stream(chat_service.send_message_stream(user_text))
        except InputTooLong as exc:
            st.error(str(exc))
