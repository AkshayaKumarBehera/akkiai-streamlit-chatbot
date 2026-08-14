"""Model/temperature overrides, conversation history browser (search/continue/
delete), and export controls. Mutates conversation state only through `store`.
"""

import streamlit as st

from config.config import Config
from models.chat import ConversationManager
from services.conversation_store import ConversationStore
from ui.auth_view import current_user, logout
from ui.formatters import conversation_to_json, conversation_to_markdown

_MODEL_OPTIONS = ["gpt-4.1", "gpt-5"]


def render_sidebar(store: ConversationStore, settings: Config, state: ConversationManager) -> Config:
    """Renders sidebar controls and returns this session's *effective* config —
    `settings` with the sidebar's model/temperature selections applied.

    `state` is the active conversation, loaded once by the caller (`app.py`)
    rather than here — `render_chat` needs it too, and each `store.load()` is
    a real Postgres round-trip; loading it twice per rerun for identical data
    was pure waste.

    Never mutates `settings` itself: it's `config.get_config()`'s process-wide
    cached singleton, shared across every session — mutating it in place would
    leak one user's model/temperature choice into every other session.
    """
    with st.sidebar:
        st.markdown("### Chatbot")

        user = current_user()
        if user is not None:
            col1, col2 = st.columns([3, 2])
            with col1:
                st.caption(f"👤 {user.username}")
            with col2:
                if st.button("Log out", use_container_width=True):
                    logout()
                    st.rerun()

        model_options = list(dict.fromkeys([settings.openai_model, *_MODEL_OPTIONS]))
        selected_model = st.selectbox("Model", options=model_options, key="selected_model")

        selected_temperature = st.slider(
            "Temperature",
            min_value=0.0,
            max_value=2.0,
            value=settings.temperature,
            step=0.1,
            key="selected_temperature",
            help="Higher = more random/creative. Lower = more focused/deterministic.",
        )

        st.caption(f"Turns this session: {len(state.messages)}")

        if st.button("🆕 New chat", use_container_width=True):
            store.clear()
            st.rerun()

        if state.messages:
            st.divider()
            st.caption("Export this conversation")
            col1, col2 = st.columns(2)
            with col1:
                st.download_button(
                    "📄 Markdown",
                    data=conversation_to_markdown(state),
                    file_name="conversation.md",
                    mime="text/markdown",
                    use_container_width=True,
                )
            with col2:
                st.download_button(
                    "💾 JSON",
                    data=conversation_to_json(state),
                    file_name="conversation.json",
                    mime="application/json",
                    use_container_width=True,
                )

        st.divider()
        st.caption("History")
        query = st.text_input(
            "Search conversations",
            key="conversation_search",
            label_visibility="collapsed",
            placeholder="🔍 Search conversations…",
        )
        summaries = store.search(query) if query else store.list_summaries()

        if not summaries:
            st.caption("No saved conversations yet." if not query else "No matches.")
        for summary in summaries:
            active = summary.id == state.id
            label = f"{'🟢 ' if active else ''}{summary.title}"
            row = st.columns([5, 1])
            with row[0]:
                if st.button(
                    label,
                    key=f"open_{summary.id}",
                    use_container_width=True,
                    disabled=active,
                    help=f"{summary.message_count} messages",
                ):
                    store.switch_to(summary.id)
                    st.rerun()
            with row[1]:
                if st.button("🗑", key=f"del_{summary.id}", help="Delete conversation"):
                    store.delete(summary.id)
                    st.rerun()

    return settings.model_copy(
        update={"openai_model": selected_model, "temperature": selected_temperature}
    )
