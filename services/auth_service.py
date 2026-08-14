"""Registration/login orchestration. Owns password hashing and login-throttling
*policy* — the repository just stores/retrieves an opaque hash string and raw
attempt-count/lockout columns, the same split as ChatService (business logic)
sitting above OpenAIService (provider adapter): provider-facing detail (here,
bcrypt, and "how many attempts is too many") stays out of the persistence layer.
"""

import logging
import time

import bcrypt

from models.user import User
from services.auth_repository import AuthRepository
from utils.exceptions import InvalidCredentials, UsernameTaken

logger = logging.getLogger(__name__)

_MIN_USERNAME_LENGTH = 3
_MAX_USERNAME_LENGTH = 50
_MIN_PASSWORD_LENGTH = 8
# bcrypt silently ignores bytes past 72; reject upfront instead of accepting
# a password whose tail is never actually checked.
_MAX_PASSWORD_BYTES = 72

# Same message for "unknown username" and "wrong password" — a different
# message per case would let an attacker enumerate valid usernames.
_INVALID_LOGIN_MESSAGE = "Incorrect username or password."

# Login throttling: the first few wrong passwords cost nothing (typos
# happen), then backoff kicks in and doubles per attempt, capped. Backoff
# over a hard lockout deliberately — a lockout that only clears via admin
# intervention is itself a denial-of-service vector against a *known*
# username, worse than the brute-force it would prevent.
_FREE_ATTEMPTS = 5
_BASE_BACKOFF_SECONDS = 30
_MAX_BACKOFF_SECONDS = 15 * 60

# Scoped deliberately to *known* usernames only — there's no per-username row
# to attach a counter to for a username that doesn't exist, and Streamlit
# doesn't expose the caller's IP for a request-level throttle. This blocks
# the higher-value attack (guessing a target's password) with what a single
# `users` table can support; it doesn't address someone enumerating many
# different usernames, which the identical error message above already
# makes low-value on its own.


class AuthService:
    def __init__(self, repository: AuthRepository) -> None:
        self._repository = repository

    def register(self, username: str, password: str) -> User:
        username = username.strip()
        if not (_MIN_USERNAME_LENGTH <= len(username) <= _MAX_USERNAME_LENGTH):
            raise InvalidCredentials(
                f"Username must be {_MIN_USERNAME_LENGTH}-{_MAX_USERNAME_LENGTH} characters."
            )
        if len(password) < _MIN_PASSWORD_LENGTH:
            raise InvalidCredentials(f"Password must be at least {_MIN_PASSWORD_LENGTH} characters.")
        if len(password.encode("utf-8")) > _MAX_PASSWORD_BYTES:
            raise InvalidCredentials(f"Password must be at most {_MAX_PASSWORD_BYTES} bytes.")

        password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        try:
            user = self._repository.create_user(username, password_hash)
        except UsernameTaken:
            logger.warning("Registration rejected: username already taken")
            raise
        logger.info("Registered user %s", user.id)
        return user

    def login(self, username: str, password: str) -> User:
        username = username.strip()
        record = self._repository.find_by_username(username)
        if record is None:
            logger.warning("Login failed: unknown username")
            raise InvalidCredentials(_INVALID_LOGIN_MESSAGE)

        now = time.time()
        if record.locked_until is not None and record.locked_until > now:
            wait_seconds = int(record.locked_until - now) + 1
            logger.warning("Login blocked: %s is backing off for %ds", record.user.id, wait_seconds)
            # Distinct from _INVALID_LOGIN_MESSAGE on purpose — telling a
            # locked-out user *why* is worth more than the marginal
            # enumeration risk of confirming the username exists, given the
            # identical-message guard above already blocks the cheaper
            # unknown-username-vs-wrong-password enumeration path.
            raise InvalidCredentials(f"Too many failed attempts. Try again in {wait_seconds}s.")

        if not bcrypt.checkpw(password.encode("utf-8"), record.password_hash.encode("utf-8")):
            failed_attempts = record.failed_attempts + 1
            locked_until = None
            if failed_attempts > _FREE_ATTEMPTS:
                backoff = min(
                    _BASE_BACKOFF_SECONDS * 2 ** (failed_attempts - _FREE_ATTEMPTS - 1),
                    _MAX_BACKOFF_SECONDS,
                )
                locked_until = now + backoff
            self._repository.record_failed_login(username, failed_attempts, locked_until)
            logger.warning("Login failed: wrong password for %s (attempt %d)", record.user.id, failed_attempts)
            raise InvalidCredentials(_INVALID_LOGIN_MESSAGE)

        self._repository.reset_failed_logins(username)
        logger.info("User %s logged in", record.user.id)
        return record.user
