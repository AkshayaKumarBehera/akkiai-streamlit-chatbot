"""Login/register gate. `require_login` renders a form and calls `st.stop()`
until the session is authenticated; every route past that call in `app.py`
only ever runs for an authenticated session — that's what "protects all
routes" for a single-page Streamlit app, which has no separate router to gate.
"""

import streamlit as st

from models.user import User
from services.auth_service import AuthService
from utils.exceptions import InvalidCredentials, UsernameTaken

_USER_KEY = "authenticated_user"
_ACTIVE_CONVERSATION_KEY = "active_conversation_id"


def current_user() -> User | None:
    return st.session_state.get(_USER_KEY)


def logout() -> None:
    st.session_state.pop(_USER_KEY, None)
    # Otherwise the next person to use this browser tab would land on the
    # previous user's active conversation id — load()/switch_to() would just
    # reject it (wrong user_id) and silently fall back to a new conversation,
    # but there's no reason to leave the stale pointer around at all.
    st.session_state.pop(_ACTIVE_CONVERSATION_KEY, None)


def require_login(auth_service: AuthService) -> User:
    """Returns the authenticated user, or renders login/register and calls
    `st.stop()` — nothing after this call executes until someone logs in.
    """
    user = current_user()
    if user is not None:
        return user

    st.title("💬 Chatbot")
    login_tab, register_tab = st.tabs(["Log in", "Register"])

    with login_tab:
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Log in", use_container_width=True)
        if submitted:
            try:
                logged_in_user = auth_service.login(username, password)
            except InvalidCredentials as exc:
                st.error(str(exc))
            else:
                st.session_state[_USER_KEY] = logged_in_user
                st.rerun()

    with register_tab:
        with st.form("register_form"):
            new_username = st.text_input("Username", key="register_username")
            new_password = st.text_input("Password", type="password", key="register_password")
            confirm_password = st.text_input(
                "Confirm password", type="password", key="register_confirm"
            )
            registered = st.form_submit_button("Create account", use_container_width=True)
        if registered:
            if new_password != confirm_password:
                st.error("Passwords don't match.")
            else:
                try:
                    new_user = auth_service.register(new_username, new_password)
                except (InvalidCredentials, UsernameTaken) as exc:
                    st.error(str(exc))
                else:
                    st.session_state[_USER_KEY] = new_user
                    st.rerun()

    st.stop()
