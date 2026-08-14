"""Clear-chat control and session info. Mutates state only through `store`, never directly."""

import streamlit as st

from config.settings import Settings
from services.conversation_store import ConversationStore


def render_sidebar(store: ConversationStore, settings: Settings) -> None:
    with st.sidebar:
        st.markdown("### Chatbot")
        st.caption(f"Model: `{settings.model_name}`")

        state = store.load()
        st.caption(f"Turns this session: {len(state.messages)}")

        if st.button("Clear chat", use_container_width=True):
            store.clear()
            st.rerun()
