"""Integration tests against a *real* Postgres — the one thing mocking SQL
can't actually verify: that the `user_id`-scoping WHERE clauses in
`PostgresConversationRepository` really do prevent cross-user access, not
just that the Python code builds the right-looking SQL string. This is the
security-critical property behind "user-specific chat history" (prompt 13).

Skipped automatically if no reachable Postgres is configured, so local
`pytest` runs are unaffected. Set `TEST_DATABASE_URL` (falls back to
`DATABASE_URL`) to run these locally — e.g. against
`docker compose up -d postgres`. CI provisions a real Postgres service
specifically so these run there unconditionally — see
`.github/workflows/ci.yml`.
"""

import os
import uuid

import psycopg
import pytest

from models.chat import Role
from services.postgres_auth_repository import PostgresAuthRepository
from services.postgres_conversation_repository import PostgresConversationRepository

_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")


def _postgres_reachable() -> bool:
    if not _DATABASE_URL:
        return False
    try:
        with psycopg.connect(_DATABASE_URL, connect_timeout=2):
            return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _postgres_reachable(),
    reason="No reachable Postgres (set TEST_DATABASE_URL, or run `docker compose up -d postgres`)",
)


@pytest.fixture
def repository() -> PostgresConversationRepository:
    return PostgresConversationRepository(database_url=_DATABASE_URL)


@pytest.fixture
def auth_repository() -> PostgresAuthRepository:
    return PostgresAuthRepository(database_url=_DATABASE_URL)


@pytest.fixture
def make_user(auth_repository):
    """Conversations have a foreign key to `users` — these tests need real
    user rows, not just arbitrary id strings, for `create`/`append_message`
    to succeed at all. Cleans up afterward: deleting a user cascades to their
    conversations and messages (ON DELETE CASCADE), so that alone is enough.
    """
    created_usernames: list[str] = []

    def _make() -> str:
        username = f"test-user-{uuid.uuid4().hex}"
        user = auth_repository.create_user(username, "not-a-real-hash-fk-only")
        created_usernames.append(username)
        return user.id

    yield _make

    with psycopg.connect(_DATABASE_URL) as conn, conn.cursor() as cur:
        for username in created_usernames:
            cur.execute("DELETE FROM users WHERE username = %s", (username,))
        conn.commit()


def test_load_returns_none_for_another_users_conversation(repository, make_user):
    owner = make_user()
    intruder = make_user()
    conversation = repository.create(owner, "sys")

    assert repository.load(intruder, conversation.id) is None
    assert repository.load(owner, conversation.id) is not None


def test_append_message_raises_for_another_users_conversation(repository, make_user):
    owner = make_user()
    intruder = make_user()
    conversation = repository.create(owner, "sys")

    with pytest.raises(LookupError):
        repository.append_message(intruder, conversation.id, Role.USER, "hi")


def test_delete_does_not_affect_another_users_conversation(repository, make_user):
    owner = make_user()
    intruder = make_user()
    conversation = repository.create(owner, "sys")

    repository.delete(intruder, conversation.id)

    assert repository.load(owner, conversation.id) is not None


def test_list_summaries_only_returns_the_calling_users_conversations(repository, make_user):
    user_a = make_user()
    user_b = make_user()
    repository.create(user_a, "sys")
    repository.create(user_b, "sys")
    repository.create(user_b, "sys")

    assert len(repository.list_summaries(user_a)) == 1
    assert len(repository.list_summaries(user_b)) == 2


def test_search_only_returns_the_calling_users_matching_conversations(repository, make_user):
    user_a = make_user()
    user_b = make_user()
    conversation_a = repository.create(user_a, "sys")
    repository.append_message(user_a, conversation_a.id, Role.USER, "a distinctive phrase")
    conversation_b = repository.create(user_b, "sys")
    repository.append_message(user_b, conversation_b.id, Role.USER, "a distinctive phrase")

    results = repository.search(user_a, "distinctive")

    assert [r.id for r in results] == [conversation_a.id]


def test_round_trip_preserves_message_order_and_usage(repository, make_user):
    user_id = make_user()
    conversation = repository.create(user_id, "sys")
    repository.append_message(user_id, conversation.id, Role.USER, "hello")
    repository.append_message(
        user_id,
        conversation.id,
        Role.ASSISTANT,
        "hi there",
        usage={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
    )

    loaded = repository.load(user_id, conversation.id)

    assert [m.content for m in loaded.messages] == ["hello", "hi there"]
    assert loaded.messages[1].usage == {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5}
