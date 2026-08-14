"""Authenticated-user identity. Deliberately has no password/hash field — that
never leaves `services/auth_service.py` and `services/postgres_auth_repository.py`,
so a stray `st.write(user)` or log line can't ever leak it.
"""

from __future__ import annotations

import time
import uuid

from pydantic import BaseModel, Field


class User(BaseModel):
    model_config = {"frozen": True}

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    username: str
    created_at: float = Field(default_factory=time.time)


class AuthRecord(BaseModel):
    """What `AuthRepository.find_by_username` returns — the user plus enough
    to check both the password and the login-throttling state in one lookup,
    rather than a second round-trip for the lockout columns.
    """

    model_config = {"frozen": True}

    user: User
    password_hash: str
    failed_attempts: int
    locked_until: float | None = None
