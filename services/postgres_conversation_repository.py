"""Postgres-backed conversation persistence, scoped by owning user. No
Streamlit import — the session-scoped 'which conversation is active' concern
lives in `ui.state.SessionStateStore`, which wraps this repository. This
class only knows how to CRUD conversations by (user_id, id); it has no notion
of "the current" one.
"""

import logging

from psycopg.types.json import Jsonb

from models.chat import ConversationManager, ConversationSummary, Message, Role
from services.postgres_pool import get_pool

logger = logging.getLogger(__name__)

_TITLE_PREVIEW_CHARS = 60


class PostgresConversationRepository:
    """CRUD for conversations/messages, keyed by (user_id, conversation_id).
    Every query filters by `user_id` — see `services/conversation_repository.py`
    for why that's what makes cross-user access impossible, not just unlikely.
    """

    def __init__(self, database_url: str) -> None:
        self._pool = get_pool(database_url)

    def create(self, user_id: str, system_prompt: str) -> ConversationManager:
        conversation = ConversationManager.fresh(system_prompt)
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO conversations (id, user_id, system_prompt) VALUES (%s, %s, %s)",
                (conversation.id, user_id, system_prompt),
            )
        logger.info("Created conversation %s", conversation.id)
        return conversation

    def load(self, user_id: str, conversation_id: str) -> ConversationManager | None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT system_prompt FROM conversations WHERE id = %s AND user_id = %s",
                (conversation_id, user_id),
            )
            row = cur.fetchone()
            if row is None:
                return None
            system_prompt = row[0]
            cur.execute(
                "SELECT id, role, content, usage, created_at FROM messages "
                "WHERE conversation_id = %s ORDER BY created_at ASC",
                (conversation_id,),
            )
            messages = [
                Message(id=r[0], role=Role(r[1]), content=r[2], usage=r[3], created_at=r[4].timestamp())
                for r in cur.fetchall()
            ]
        return ConversationManager(id=conversation_id, system_prompt=system_prompt, messages=messages)

    def append_message(
        self,
        user_id: str,
        conversation_id: str,
        role: Role,
        content: str,
        usage: dict[str, int] | None = None,
    ) -> Message:
        message = Message(role=role, content=content, usage=usage)
        with self._pool.connection() as conn, conn.cursor() as cur:
            # Doubles as the ownership check: only touches (and only proceeds
            # past) a conversation that belongs to this user_id.
            cur.execute(
                "UPDATE conversations SET updated_at = now() WHERE id = %s AND user_id = %s RETURNING id",
                (conversation_id, user_id),
            )
            if cur.fetchone() is None:
                raise LookupError(f"Conversation {conversation_id} not found for this user.")
            cur.execute(
                "INSERT INTO messages (id, conversation_id, role, content, usage, created_at) "
                "VALUES (%s, %s, %s, %s, %s, to_timestamp(%s))",
                (
                    message.id,
                    conversation_id,
                    message.role.value,
                    message.content,
                    Jsonb(message.usage) if message.usage else None,
                    message.created_at,
                ),
            )
            if role == Role.USER:
                # Only ever set once — the first user turn becomes the title,
                # so re-sending doesn't relabel an older, already-titled chat.
                cur.execute(
                    "UPDATE conversations SET title = %s WHERE id = %s AND title IS NULL",
                    (content[:_TITLE_PREVIEW_CHARS], conversation_id),
                )
        return message

    def delete(self, user_id: str, conversation_id: str) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM conversations WHERE id = %s AND user_id = %s", (conversation_id, user_id)
            )
        logger.info("Deleted conversation %s", conversation_id)

    def list_summaries(self, user_id: str) -> list[ConversationSummary]:
        return self._query_summaries(user_id)

    def search(self, user_id: str, query: str) -> list[ConversationSummary]:
        return self._query_summaries(user_id, query)

    def _query_summaries(self, user_id: str, query: str | None = None) -> list[ConversationSummary]:
        sql = """
            SELECT c.id, COALESCE(c.title, 'New conversation'), c.created_at, c.updated_at,
                   (SELECT count(*) FROM messages m WHERE m.conversation_id = c.id)
            FROM conversations c
            WHERE c.user_id = %s
        """
        params: tuple = (user_id,)
        if query:
            sql += """
                AND (c.title ILIKE %s
                     OR EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id AND m.content ILIKE %s))
            """
            like = f"%{query}%"
            params = (*params, like, like)
        sql += " ORDER BY c.updated_at DESC"
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return [
            ConversationSummary(
                id=r[0],
                title=r[1],
                created_at=r[2].timestamp(),
                updated_at=r[3].timestamp(),
                message_count=r[4],
            )
            for r in rows
        ]
