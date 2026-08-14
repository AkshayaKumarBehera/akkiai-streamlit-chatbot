"""Streamlit entrypoint & composition root.

This is the ONLY file that knows every concrete class — it builds the real
OpenAI client and the real session-state store, then hands them to ChatService
and the UI as abstractions. Nothing below this file imports a concretion it
wasn't handed.
"""

import logging

import streamlit as st
from pydantic import ValidationError

from config.settings import get_settings
from services.chat_service import ChatService
from services.openai_client import OpenAIChatClient
from ui.chat_view import render_chat
from ui.sidebar import render_sidebar
from ui.state import SessionStateStore, get_or_create_session_id
from utils.logging_config import configure_logging, get_session_logger

st.set_page_config(page_title="Chatbot", page_icon="💬", layout="centered")
configure_logging(level=logging.INFO)

try:
    settings = get_settings()
except ValidationError:
    st.error(
        "Missing or invalid configuration. Copy `.env.example` to `.env` and set "
        "`OPENAI_API_KEY` before running the app."
    )
    st.stop()

session_id = get_or_create_session_id()
logger = get_session_logger(__name__, session_id)

store = SessionStateStore(system_prompt=settings.system_prompt)
llm_client = OpenAIChatClient(settings=settings)
chat_service = ChatService(llm_client=llm_client, store=store, settings=settings)

st.title("💬 Chatbot")

render_sidebar(store=store, settings=settings)
render_chat(chat_service=chat_service, store=store, settings=settings)
