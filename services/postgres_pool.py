"""Shared Postgres connection pool + schema bootstrap for every Postgres-backed
repository. One pool per `database_url` per process — `PostgresAuthRepository`
and `PostgresConversationRepository` both call `get_pool` for the same URL and
share the same pool and the same one-time schema setup, rather than each
opening its own.
"""

import logging
from functools import lru_cache

import psycopg
from psycopg_pool import ConnectionPool

logger = logging.getLogger(__name__)


@lru_cache
def get_pool(database_url: str) -> ConnectionPool:
    pool = ConnectionPool(database_url, min_size=1, max_size=5, kwargs={"autocommit": True}, open=True)
    with pool.connection() as conn:
        _ensure_schema(conn)
    logger.info("Connected to Postgres")
    return pool


def _ensure_schema(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        # Added after `users` already shipped without login-throttling —
        # ADD COLUMN IF NOT EXISTS so this is a no-op on a fresh table (which
        # never had these columns to begin with) and a real migration on one
        # that predates AuthService's brute-force backoff.
        cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS failed_attempts INTEGER NOT NULL DEFAULT 0")
        cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                system_prompt TEXT NOT NULL,
                title TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        # Added after conversations already shipped without a user concept —
        # nullable rather than NOT NULL so this doesn't fail against a database
        # that already has rows from before authentication existed. New rows
        # always get one; see PostgresConversationRepository.create.
        cur.execute("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS user_id TEXT REFERENCES users(id) ON DELETE CASCADE")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                usage JSONB,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages (conversation_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_conversations_user_id ON conversations (user_id)")
