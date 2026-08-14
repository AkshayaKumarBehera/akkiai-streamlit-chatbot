"""Renders history and streams the live reply. The only UI module that talks to ChatService."""

import json

import streamlit as st
import streamlit.components.v1 as components

from config.config import Config
from models.chat import ConversationManager, Role
from services.chat_service import ChatService
from services.conversation_store import ConversationStore
from ui.formatters import format_usage
from utils.exceptions import InputTooLong


def render_chat(
    chat_service: ChatService, store: ConversationStore, settings: Config, state: ConversationManager
) -> None:
    """`state` is the active conversation, loaded once by the caller
    (`app.py`) — see `ui/sidebar.py`'s `render_sidebar` docstring for why
    it's passed in rather than loaded here too.
    """
    for message in state.messages:
        with st.chat_message(message.role.value):
            st.markdown(message.content)
            if message.role == Role.ASSISTANT:
                _render_usage(message.usage)
                _render_copy_button(message.content)

    st.caption(f"Limit: {settings.max_input_chars} characters per message.")

    # `max_chars` enforces the limit in the widget itself; ChatService re-checks
    # it too (services/chat_service.py) as a boundary guard, not a duplicated UX.
    user_text = st.chat_input("Ask a question…", max_chars=settings.max_input_chars)
    if not user_text:
        return

    with st.chat_message("user"):
        st.markdown(user_text)
        st.caption(f"{len(user_text)} / {settings.max_input_chars} characters")

    with st.chat_message("assistant"):
        stream = chat_service.send_message_stream(user_text)
        try:
            with st.spinner("Thinking…"):
                first_chunk = next(stream, "")
        except InputTooLong as exc:
            st.error(str(exc))
            return

        def _reply():
            if first_chunk:
                yield first_chunk
            yield from stream

        full_reply = st.write_stream(_reply())

        # This `store.load()` is deliberate, not the redundant kind fixed
        # above: it happens *after* ChatService's internal store.append_message
        # calls, so it's the one place in this function that needs a fresh
        # read rather than the `state` passed in at the top — Postgres-backed
        # load() hands back a freshly-queried object each call, never the
        # same instance ChatService mutated internally.
        current = store.load()
        latest_usage = current.messages[-1].usage if current.messages else None
        _render_usage(latest_usage)
        _render_copy_button(full_reply)


def _render_usage(usage: dict[str, int] | None) -> None:
    text = format_usage(usage)
    if text:
        st.caption(text)


def _render_copy_button(text: str) -> None:
    """A native `st.button` can't write to the clipboard — Streamlit reruns the
    whole script on click and has no browser API access from Python. This
    renders a tiny sandboxed HTML/JS button instead. `json.dumps` embeds `text`
    as a JS string literal safely (handles quotes/newlines without breaking out
    of the string) rather than interpolating it raw.
    """
    payload = json.dumps(text)
    components.html(
        f"""
        <style>
          html, body {{ margin: 0; padding: 0; background: transparent; }}
          button {{
            font-size: 0.75rem; padding: 3px 10px; border-radius: 6px;
            border: 1px solid #888; background: transparent; color: #888;
            cursor: pointer;
          }}
          button:hover {{ background: rgba(128, 128, 128, 0.15); }}
        </style>
        <button onclick="navigator.clipboard.writeText({payload})">📋 Copy</button>
        """,
        height=32,
    )
