"""Persistence contract for user accounts. Deliberately knows nothing about
hashing or lockout *policy* — it stores/retrieves an opaque `password_hash`
string and the raw attempt-count/lockout-expiry columns; verifying a password
and deciding thresholds/backoff durations is `services.auth_service.AuthService`'s
job. No Streamlit import: the concrete implementation is
`services.postgres_auth_repository.PostgresAuthRepository`.
"""

from typing import Protocol

from models.user import AuthRecord, User


class AuthRepository(Protocol):
    def create_user(self, username: str, password_hash: str) -> User:
        """Persists a new user. Raises `utils.exceptions.UsernameTaken` if the
        username is already registered."""
        ...

    def find_by_username(self, username: str) -> AuthRecord | None:
        """The user, their stored password hash, and current login-throttling
        state, or None if no such user."""
        ...

    def record_failed_login(self, username: str, failed_attempts: int, locked_until: float | None) -> None:
        """Persists the new attempt count / lockout expiry after a failed login."""
        ...

    def reset_failed_logins(self, username: str) -> None:
        """Clears the attempt counter and lockout after a successful login."""
        ...
