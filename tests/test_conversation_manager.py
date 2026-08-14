import pytest
from pydantic import ValidationError

from models.chat import ConversationManager, Message, Role


def test_message_defaults_id_and_created_at_are_generated():
    first = Message(role=Role.USER, content="hi")
    second = Message(role=Role.USER, content="hi")

    assert first.id != second.id
    assert first.created_at > 0
    assert first.usage is None


def test_message_to_provider_format():
    message = Message(role=Role.ASSISTANT, content="hello")

    assert message.to_provider_format() == {"role": "assistant", "content": "hello"}


def test_message_is_frozen():
    message = Message(role=Role.USER, content="hi")

    with pytest.raises(ValidationError):
        message.content = "changed"


def test_fresh_creates_empty_conversation_with_unique_id():
    first = ConversationManager.fresh("system prompt")
    second = ConversationManager.fresh("system prompt")

    assert first.id != second.id
    assert first.system_prompt == "system prompt"
    assert first.messages == []


def test_add_message_appends_and_returns_the_message():
    state = ConversationManager.fresh("sys")

    message = state.add_message(Role.USER, "hi", usage={"input_tokens": 1, "output_tokens": 0, "total_tokens": 1})

    assert state.messages == [message]
    assert message.role == Role.USER
    assert message.content == "hi"
    assert message.usage == {"input_tokens": 1, "output_tokens": 0, "total_tokens": 1}


def test_get_messages_returns_a_copy_not_the_live_list():
    state = ConversationManager.fresh("sys")
    state.add_message(Role.USER, "hi")

    snapshot = state.get_messages()
    snapshot.append(Message(role=Role.ASSISTANT, content="not really added"))

    assert len(state.messages) == 1


def test_clear_empties_messages_but_keeps_system_prompt():
    state = ConversationManager.fresh("sys")
    state.add_message(Role.USER, "hi")

    state.clear()

    assert state.messages == []
    assert state.system_prompt == "sys"


def test_truncate_history_keeps_only_the_most_recent_n_messages():
    state = ConversationManager.fresh("sys")
    for i in range(5):
        state.add_message(Role.USER, f"turn {i}")

    trimmed = state.truncate_history(2)

    assert [m.content for m in trimmed] == ["turn 3", "turn 4"]


def test_truncate_history_returns_everything_when_max_turns_is_zero():
    state = ConversationManager.fresh("sys")
    for i in range(3):
        state.add_message(Role.USER, f"turn {i}")

    assert len(state.truncate_history(0)) == 3


def test_to_provider_input_prepends_system_prompt_and_trims_history():
    state = ConversationManager.fresh("You are helpful.")
    for i in range(5):
        state.add_message(Role.USER, f"turn {i}")

    provider_input = state.to_provider_input(max_turns=2)

    assert provider_input[0] == {"role": "system", "content": "You are helpful."}
    assert provider_input[1:] == [
        {"role": "user", "content": "turn 3"},
        {"role": "user", "content": "turn 4"},
    ]
