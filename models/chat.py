"""Domain models: the shared vocabulary every layer passes instead of bare dicts."""

from __future__ import annotations

import time
import uuid
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class Message(BaseModel):
    """A single turn. Immutable once constructed."""

    model_config = {"frozen": True}

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    role: Role
    content: str
    created_at: float = Field(default_factory=time.time)

    def to_provider_format(self) -> dict[str, str]:
        """Shape expected by the OpenAI Responses API `input` list."""
        return {"role": self.role.value, "content": self.content}


class ConversationState(BaseModel):
    """Everything one browser-tab session needs: the system prompt plus history."""

    system_prompt: str
    messages: list[Message] = Field(default_factory=list)

    def add(self, role: Role, content: str) -> Message:
        message = Message(role=role, content=content)
        self.messages.append(message)
        return message

    def trimmed_history(self, max_turns: int) -> list[Message]:
        """Last `max_turns` messages, bounding token cost as the conversation grows."""
        return self.messages[-max_turns:] if max_turns > 0 else list(self.messages)

    def to_provider_input(self, max_turns: int) -> list[dict[str, str]]:
        system = Message(role=Role.SYSTEM, content=self.system_prompt)
        history = self.trimmed_history(max_turns)
        return [system.to_provider_format(), *(m.to_provider_format() for m in history)]

    @classmethod
    def fresh(cls, system_prompt: str) -> Self:
        return cls(system_prompt=system_prompt)
