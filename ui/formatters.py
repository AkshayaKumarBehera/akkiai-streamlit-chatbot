"""Pure formatting helpers for the chat UI — no Streamlit import, unlike
everything else in `ui/`, specifically so these are unit-testable directly
without a running Streamlit script context. `ui/chat_view.py` and
`ui/sidebar.py` call these rather than building strings inline.
"""

import json

from models.chat import ConversationManager, Role


def conversation_to_markdown(state: ConversationManager) -> str:
    lines = [f"**{'You' if m.role == Role.USER else 'Assistant'}:** {m.content}\n" for m in state.messages]
    return "\n".join(lines)


def conversation_to_json(state: ConversationManager) -> str:
    return json.dumps(
        [{"role": m.role.value, "content": m.content} for m in state.messages], indent=2
    )


def format_usage(usage: dict[str, int] | None) -> str | None:
    """Caption text for token usage, or None if there's nothing to show."""
    if not usage:
        return None
    return (
        f"Tokens — in: {usage.get('input_tokens', 'n/a')}, "
        f"out: {usage.get('output_tokens', 'n/a')}, "
        f"total: {usage.get('total_tokens', 'n/a')}"
    )
