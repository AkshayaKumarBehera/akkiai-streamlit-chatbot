"""Streamlit entrypoint & composition root.

This is the ONLY file that knows every concrete class — it builds the real
OpenAI client and the real session-state store, then hands them to ChatService
and the UI as abstractions. Nothing below this file imports a concretion it
wasn't handed.
"""

import logging

import streamlit as st

from config.config import get_config
from services.auth_service import AuthService
from services.chat_service import ChatService
from services.openai_service import OpenAIService
from services.postgres_auth_repository import PostgresAuthRepository
from services.postgres_conversation_repository import PostgresConversationRepository
from ui.auth_view import require_login
from ui.chat_view import render_chat
from ui.sidebar import render_sidebar
from ui.state import SessionStateStore, get_or_create_session_id
from utils.exceptions import ConfigurationError
from utils.logger import configure_logging, get_session_logger

st.set_page_config(page_title="Chatbot", page_icon="💬", layout="centered")

try:
    settings = get_config()
except ConfigurationError as exc:
    st.error(str(exc))
    st.stop()

configure_logging(level=getattr(logging, settings.log_level), log_file=settings.log_file)

with open("assets/custom.css") as css_file:
    st.markdown(f"<style>{css_file.read()}</style>", unsafe_allow_html=True)

session_id = get_or_create_session_id()
logger = get_session_logger(__name__, session_id)

# Every route below this line only runs for an authenticated session —
# require_login renders the login/register form and st.stop()s otherwise,
# which is what "protects all routes" means for a single-page Streamlit app.
auth_repository = PostgresAuthRepository(database_url=settings.database_url)
auth_service = AuthService(repository=auth_repository)
user = require_login(auth_service)

st.title("💬 Chatbot")

repository = PostgresConversationRepository(database_url=settings.database_url)
store = SessionStateStore(repository=repository, user_id=user.id, system_prompt=settings.system_prompt)
# Loaded once per rerun and passed to both render_sidebar and render_chat —
# each previously called store.load() itself, meaning two Postgres
# round-trips for identical data on every single interaction, not just a
# sent message. See ui/sidebar.py's render_sidebar docstring.
state = store.load()

# Sidebar renders first: its model/temperature widgets return this session's
# chosen values synchronously, so the services built below use them.
effective_settings = render_sidebar(store=store, settings=settings, state=state)

llm_client = OpenAIService(settings=effective_settings)
chat_service = ChatService(llm_client=llm_client, store=store, settings=effective_settings)

render_chat(chat_service=chat_service, store=store, settings=effective_settings, state=state)
