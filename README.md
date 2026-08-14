# streamlit-openai-chatbot

A stateful chatbot: Streamlit UI, OpenAI Python SDK, GPT-5 / GPT-4.1, conversation
persisted for the life of the browser tab. Layered so the UI never imports the
OpenAI SDK and the service layer never imports Streamlit — see the architecture
doc for the full rationale: https://claude.ai/code/artifact/51fe20d1-2c17-4393-b6e9-82b376e974a0

## Quickstart

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env   # then set OPENAI_API_KEY

streamlit run app.py
```

## Layout

```
app.py            composition root — the only file wiring concrete classes together
config/           env-var settings, validated once at startup
models/           Role, Message, ConversationState — the shared vocabulary
services/         LLMClient + ConversationStore protocols, OpenAIChatClient, ChatService
ui/               Streamlit views — session-state ownership, chat rendering, sidebar
utils/            exceptions, retry/backoff, logging
tests/            ChatService tested against fakes; OpenAIChatClient against a mocked SDK
```

## Testing

```bash
pytest
```

`tests/test_chat_service.py` runs with zero network calls (a `FakeLLMClient`
satisfies the same `LLMClient` protocol the real adapter does). `tests/test_openai_client.py`
mocks the OpenAI SDK response and exercises the real `openai`/`httpx` exception
types to verify the error-mapping in `services/openai_client.py`.

## Notes on this scaffold

- Targets **Python 3.12+** — this was scaffolded without a 3.12 interpreter available
  in the authoring environment, so files are syntax-checked (`py_compile`) but the
  app has not been run end-to-end yet. Run it locally before relying on it.
- `settings.max_retries` drives `OpenAIChatClient`'s retry policy per-instance
  (wired in `__init__`, not hardcoded) — transient errors only; auth/validation
  errors fail immediately.
- Streaming (`ChatService.send_message_stream`) is intentionally *not* retried —
  restarting a stream after partial output has already rendered would
  duplicate or garble the reply. The blocking path (`send_message`) is.
- Swapping model or provider: change `MODEL_NAME` in `.env` for GPT-5 ↔ GPT-4.1,
  or add a new class implementing `services.llm_client.LLMClient` for a different
  provider entirely — `ChatService` and the UI need no changes either way.
