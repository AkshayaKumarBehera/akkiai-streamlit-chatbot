"""Postgres-backed user accounts. No Streamlit import, no hashing or
lockout-policy logic — see `services/auth_repository.py` for why that split
exists.
"""

import logging
from datetime import UTC, datetime

import psycopg

from models.user import AuthRecord, User
from services.postgres_pool import get_pool
from utils.exceptions import UsernameTaken

logger = logging.getLogger(__name__)


class PostgresAuthRepository:
    def __init__(self, database_url: str) -> None:
        self._pool = get_pool(database_url)

    def create_user(self, username: str, password_hash: str) -> User:
        user = User(username=username)
        try:
            with self._pool.connection() as conn, conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (id, username, password_hash, created_at) "
                    "VALUES (%s, %s, %s, to_timestamp(%s))",
                    (user.id, username, password_hash, user.created_at),
                )
        except psycopg.errors.UniqueViolation as exc:
            raise UsernameTaken(f"Username {username!r} is already taken.") from exc
        logger.info("Created user %s", user.id)
        return user

    def find_by_username(self, username: str) -> AuthRecord | None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, created_at, password_hash, failed_attempts, locked_until "
                "FROM users WHERE username = %s",
                (username,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return AuthRecord(
            user=User(id=row[0], username=row[1], created_at=row[2].timestamp()),
            password_hash=row[3],
            failed_attempts=row[4],
            locked_until=row[5].timestamp() if row[5] is not None else None,
        )

    def record_failed_login(self, username: str, failed_attempts: int, locked_until: float | None) -> None:
        locked_until_dt = datetime.fromtimestamp(locked_until, tz=UTC) if locked_until is not None else None
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET failed_attempts = %s, locked_until = %s WHERE username = %s",
                (failed_attempts, locked_until_dt, username),
            )

    def reset_failed_logins(self, username: str) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE username = %s",
                (username,),
            )
