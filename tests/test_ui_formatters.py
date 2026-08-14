import json

from models.chat import ConversationManager, Role
from ui.formatters import conversation_to_json, conversation_to_markdown, format_usage


def _conversation_with_messages() -> ConversationManager:
    state = ConversationManager.fresh("sys")
    state.add_message(Role.USER, "Hello")
    state.add_message(Role.ASSISTANT, "Hi there")
    return state


def test_conversation_to_markdown_labels_user_and_assistant_turns():
    markdown = conversation_to_markdown(_conversation_with_messages())

    assert "**You:** Hello" in markdown
    assert "**Assistant:** Hi there" in markdown


def test_conversation_to_markdown_empty_conversation_is_empty_string():
    assert conversation_to_markdown(ConversationManager.fresh("sys")) == ""


def test_conversation_to_json_round_trips_role_and_content():
    payload = json.loads(conversation_to_json(_conversation_with_messages()))

    assert payload == [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi there"},
    ]


def test_conversation_to_json_omits_ids_timestamps_and_usage():
    state = ConversationManager.fresh("sys")
    state.add_message(Role.ASSISTANT, "hi", usage={"input_tokens": 1, "output_tokens": 1, "total_tokens": 2})

    payload = json.loads(conversation_to_json(state))

    assert payload == [{"role": "assistant", "content": "hi"}]


def test_format_usage_returns_none_when_no_usage():
    assert format_usage(None) is None
    assert format_usage({}) is None


def test_format_usage_formats_known_fields():
    text = format_usage({"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})

    assert text == "Tokens — in: 10, out: 5, total: 15"


def test_format_usage_handles_missing_fields_gracefully():
    text = format_usage({"input_tokens": 3})

    assert "in: 3" in text
    assert "out: n/a" in text
    assert "total: n/a" in text
