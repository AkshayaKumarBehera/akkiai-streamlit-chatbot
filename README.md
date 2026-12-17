# akkiai-streamlit-chatbot

A stateful chatbot: Streamlit UI, OpenAI Python SDK, GPT-5 / GPT-4.1, conversation
history persisted to Postgres — chats survive across browser sessions and app
restarts, not just for the life of one tab. Layered so the UI never imports the
OpenAI SDK and the service layer never imports Streamlit; the Layout section below
explains how the layers fit together.

## Quickstart

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

docker compose up -d postgres   # starts just Postgres, on localhost:5432

cp .env.example .env   # then set OPENAI_API_KEY — DATABASE_URL already matches docker-compose.yml

streamlit run app.py
```

Prefer to run the app itself in a container too, instead of `streamlit run`
directly? See [DEPLOYMENT.md](DEPLOYMENT.md) — `docker compose up --build`
(no service name — starts *both* `postgres` and the app's own `app` service)
builds the image from the `Dockerfile` and runs the full stack. That needs
`.env` to already exist first (`app`'s `env_file:` entry in
`docker-compose.yml` requires it), which is why the command above scopes
`docker compose up` to just `postgres` — so it works before `.env` exists.

No Postgres server of your own? Point `DATABASE_URL` in `.env` at any reachable
Postgres instance instead — the app creates its `users`/`conversations`/`messages`
tables itself on first connect (`services/postgres_pool.py`), no migration
step needed. The app is behind a login now (see "Authentication" below) — the
first thing you'll see is a register/log-in screen, not the chat.

Already have a database from before authentication existed? `conversations`
gains a nullable `user_id` column automatically (`ALTER TABLE ... ADD COLUMN
IF NOT EXISTS`), but any conversations created before that column existed
have no owner and won't show up for anyone. With no real data at stake yet,
the simplest fix is usually `docker compose down -v && docker compose up -d`
to start clean.

## Layout

```
app.py            composition root — the only file wiring concrete classes together
Dockerfile, .dockerignore, requirements.txt   container image (see DEPLOYMENT.md)
docker-compose.yml   local Postgres, or the full app+Postgres stack (see DEPLOYMENT.md)
.github/workflows/   CI: lint + test on every push/PR (see REVIEW.md)
.streamlit/       config.toml — dark theme by default
config/           env-var settings, validated once at startup
models/           Role, Message, ConversationManager, ConversationSummary, User
services/         LLMClient, ConversationStore, ConversationRepository, AuthRepository
                   protocols; OpenAIService, ChatService, AuthService,
                   PostgresConversationRepository, PostgresAuthRepository, postgres_pool
ui/               Streamlit views — auth gate, session-state ownership, chat, sidebar
utils/            exceptions, retry/backoff, logger.py (console + rotating file)
tests/            ChatService/AuthService tested against fakes; OpenAIService against a mocked SDK
```

## Authentication

- **Login page**: `ui/auth_view.py`'s `require_login` — tabs for log in /
  register. Called at the very top of `app.py`, before anything else is
  built, and it `st.stop()`s if there's no authenticated user in
  `st.session_state`. Since this app is a single Streamlit page (no router),
  that one gate *is* "protect all routes" — nothing past that call ever
  executes for an unauthenticated session.
- **Users table**: `users (id, username UNIQUE, password_hash, created_at)`,
  created alongside the conversation tables in `services/postgres_pool.py`.
- **Password hashing**: `bcrypt`, in `services/auth_service.py` — the
  repository layer (`services/postgres_auth_repository.py`) only ever sees an
  opaque hash string, never a plaintext password or the hashing algorithm
  itself, mirroring the `ChatService`/`OpenAIService` split (business logic
  vs. provider-specific adapter). Passwords are capped at 72 bytes (bcrypt's
  own limit) and validated (min length, etc.) before hashing.
- **Login vs. register error messages are identical** ("Incorrect username or
  password") whether the username doesn't exist or the password is wrong —
  distinguishing them would let a login form be used to enumerate valid
  usernames. Covered by `test_login_error_message_is_identical_for_unknown_user_and_wrong_password`
  in `tests/test_auth_service.py`.
- **Session management**: the logged-in `User` lives in `st.session_state`,
  set once at login and read by `ui/auth_view.current_user()` everywhere else.
  This is appropriate for a single-server Streamlit deployment (session state
  is server-side, per browser tab, tied to that one process) — it would *not*
  carry over correctly behind a load balancer with multiple app replicas
  without sticky sessions or an external session store; this app has neither,
  so that's out of scope here, not silently broken.
- **Logout**: `ui/auth_view.logout()` clears both the authenticated user and
  the active-conversation pointer from `st.session_state` — otherwise the
  next person on the same browser tab would land on the previous user's
  conversation id (harmless, since every repository query is
  `user_id`-scoped and would just reject it and fall back to a new
  conversation — but there's no reason to leave the stale pointer sitting
  there).
- **User-specific chat history**: every `ConversationRepository` method takes
  `user_id` explicitly (see `services/conversation_repository.py`) — never
  inferred from anything client-editable, always the authenticated session's
  own id, threaded in once by `ui/state.py`'s `SessionStateStore` at
  construction. `append_message` re-checks ownership on every call (`UPDATE
  conversations ... WHERE id = %s AND user_id = %s`) before writing a
  message, not just at `load()` time.

## Persistent chat history

Every message is written to Postgres as it happens (`ConversationStore.append_message`
in `services/chat_service.py`), not batched at the end of a turn — a crash
mid-turn never loses the half that already completed.

- **Two layers, one seam**: `services/conversation_repository.py` (protocol)
  and `services/postgres_conversation_repository.py` (concrete) are plain
  CRUD against a conversation id — no Streamlit import, no notion of "the
  current" conversation. `ui/state.py`'s `SessionStateStore` is what tracks
  *which* conversation is active for this browser tab (a single id in
  `st.session_state`) and layers that onto the repository — the same seam
  `ui/state.py` has held since the original scaffold, just fronting Postgres
  instead of pure in-memory state now.
- **Schema**: two tables, `conversations` (id, system_prompt, title,
  created_at, updated_at) and `messages` (id, conversation_id, role, content,
  usage JSONB, created_at), created automatically on first connect — no
  migration tooling for a schema this small.
- **Search**: `ILIKE` across conversation titles and message content — simple
  and correct at the scale of one user's chat history; would want a `tsvector`
  full-text index before this scaled to many users/very long histories.
- **Connection handling**: a `psycopg_pool.ConnectionPool`, cached per
  `database_url` via `functools.lru_cache` so Streamlit's reruns (which
  re-execute `app.py` top to bottom on every interaction) reuse the same pool
  instead of opening a new connection each time.
- **New chat vs. delete**: the sidebar's "New chat" starts a fresh conversation
  without touching the old one — it stays in history. "🗑" is what actually
  deletes a conversation (`ON DELETE CASCADE` removes its messages too).

## UI features

- **Dark theme** by default (`.streamlit/config.toml`), switchable from Streamlit's
  own ⋮ menu.
- **Sidebar**: model selector and temperature slider — these build a per-session
  `Config` override (`settings.model_copy(update={...})` in `ui/sidebar.py`)
  rather than mutating the shared, process-wide cached `Config`, so one user's
  choice never leaks into another session's requests.
- **New chat**, and **export** the conversation as Markdown or JSON via
  `st.download_button`, once there's at least one message. See "Persistent
  chat history" above for search/continue/delete of past conversations.
- **Character counter**: shown after a message is sent (Streamlit's `chat_input`
  doesn't emit per-keystroke events, so a live-as-you-type counter isn't
  feasible without a custom JS component — the limit is shown upfront as a
  caption instead).
- **Token usage**: shown under each assistant reply when the provider returns
  it (`response.usage` on the Responses API).
- **Markdown, code syntax highlighting, tables, LaTeX**: all handled natively
  by `st.markdown`/`st.write_stream` — no extra code needed.
- **Copy button**: under each assistant reply. Native Streamlit has no
  clipboard API, so this renders a small sandboxed HTML/JS button
  (`streamlit.components.v1.html`) that calls `navigator.clipboard.writeText`;
  message text is passed through `json.dumps` to embed it safely as a JS
  string literal.
- **Loading animation**: `st.spinner` while waiting for the first token, then
  `st.write_stream` for progressive rendering (from prompt 3/7).

## Testing

```bash
pytest   # runs with coverage automatically (pytest-cov, configured in pyproject.toml)
```

| Test file | What it covers |
|---|---|
| `test_chat_service.py` | `ChatService`, against `FakeLLMClient` + `InMemoryConversationStore` — zero network calls |
| `test_openai_service.py` | `OpenAIService`, blocking *and* streaming, every mapped error type, against a mocked `openai` SDK response (real `openai`/`httpx` exception objects, not fakes) |
| `test_auth_service.py` | `AuthService` — real `bcrypt` hashing, against a `FakeAuthRepository` |
| `test_conversation_manager.py` | `Message`/`ConversationManager` — truncation, `to_provider_input`, immutability |
| `test_config.py` | `Config`/`get_config` — missing/invalid env vars, the `OPENAI_MODEL`/`MODEL_NAME` alias, `ConfigurationError` wrapping. Isolated from your real `.env`/shell env via `monkeypatch` + `tmp_path` |
| `test_logger.py` | `RedactingFormatter`, `CorrelationIdFilter`, idempotency, the cross-logger correlation-id regression covered in "Logging" above |
| `test_session_state.py` | `SessionStateStore`, against a fake `ConversationRepository` with `st.session_state` monkeypatched to a plain dict |
| `test_ui_formatters.py` | The pure logic extracted into `ui/formatters.py` (see below) |
| `test_postgres_conversation_repository_integration.py` | **Real Postgres**, not mocked — specifically the `user_id`-scoping that makes cross-user data isolation actually true, not just intended. Skipped automatically if no reachable Postgres is configured (`TEST_DATABASE_URL`, falling back to `DATABASE_URL`); runs unconditionally in CI. |

**Coverage target**: `pyproject.toml`'s `[tool.coverage.report]` sets
`fail_under = 90` — `pytest` fails if coverage drops below that. It's scoped
to what's actually unit-testable, via `[tool.coverage.run] omit`:

- `app.py` — a Streamlit script's top-level side effects, exercised by
  running the app, not by pytest.
- `services/postgres_pool.py`, `postgres_conversation_repository.py`,
  `postgres_auth_repository.py` — talk to a real Postgres server. The
  integration test above now covers part of `postgres_conversation_repository.py`
  for real, but not exhaustively, and `postgres_pool.py`/`postgres_auth_repository.py`
  still have no real-database coverage at all — all three stay omitted
  rather than risking the 90% gate on numbers this project can't verify
  ahead of time.
- `ui/chat_view.py`, `ui/sidebar.py`, `ui/auth_view.py` — `st.sidebar`/
  `st.chat_message`/`st.form`/etc. orchestration that needs a live Streamlit
  app context to execute meaningfully. Unit-testing it would mean either
  `streamlit.testing.v1.AppTest`-based integration tests (not set up here) or
  mocking most of `streamlit`, which verifies the mock rather than real
  widget behavior. Their actual *logic* — string formatting for exports/token
  captions — was extracted into `ui/formatters.py` specifically so it could
  be unit-tested directly instead of skipped along with the rest.

I wasn't able to run `pytest --cov` in this environment (Python 3.9.6, no
project dependencies installed — same limitation noted in every prior prompt
in this project's history) to confirm the actual percentage achieved. Run it
locally to see the real number and `--cov-report=term-missing` output for any
gaps.

## Deployment

`Dockerfile`, `docker-compose.yml`, `.dockerignore`, and `requirements.txt`
(for Streamlit Community Cloud, which doesn't read `pyproject.toml`) are all
at the repo root. Full deployment steps — Streamlit Community Cloud, Azure
App Service, AWS ECS, Google Cloud Run, plus environment-variable/secrets
management common to all four — are in **[DEPLOYMENT.md](DEPLOYMENT.md)**.

## CI/CD

`.github/workflows/ci.yml` runs on every push to `main` and every pull
request: `ruff check .`, then the full `pytest` suite (with coverage gate)
against a real Postgres service container — the same one that makes
`test_postgres_conversation_repository_integration.py` run for real instead
of skipping. No CD (auto-deploy) stage yet — see
**[REVIEW.md](REVIEW.md)** for why that's a deliberate gap, not an oversight.

## Production readiness review

**[REVIEW.md](REVIEW.md)** — a Principal-Engineer-style pass across
architecture, code quality, performance, security, scalability,
maintainability, testing, deployment, and CI/CD. States plainly what's
already solid, what got fixed as part of that review (a real duplicate-query
performance bug, login brute-force throttling, the CI pipeline and Postgres
integration tests above), and what's flagged as a recommendation rather than
silently implemented, because it's a product or infrastructure decision
(session-expiry policy, dependency lockfile tooling, per-user rate limits,
password reset, choosing a CD target, and the project's license).

## Notes on this scaffold

- Targets **Python 3.12+** — this was scaffolded without a 3.12 interpreter available
  in the authoring environment, so files are syntax-checked (`py_compile`) but the
  app has not been run end-to-end yet. Run it locally before relying on it.
- `settings.max_retries` drives `OpenAIService`'s retry policy per-instance
  (wired in `__init__`, not hardcoded) — transient errors only; auth/validation
  errors fail immediately.
- Streaming (`ChatService.send_message_stream`) is intentionally *not* retried —
  restarting a stream after partial output has already rendered would
  duplicate or garble the reply. The blocking path (`send_message`) is.
- Swapping model or provider: change `OPENAI_MODEL` in `.env` for GPT-5 ↔ GPT-4.1
  (`MODEL_NAME` is still accepted as a legacy alias),
  or add a new class implementing `services.llm_client.LLMClient` for a different
  provider entirely — `ChatService` and the UI need no changes either way.
- Logging (`utils/logger.py`): every log line carries a per-session correlation
  id, stamped via a `contextvars`-based filter attached to the handlers
  themselves — not to one specific logger — so it applies uniformly across
  every module, not just the one `app.py` calls `get_session_logger` on. Logs
  go to both stdout and a rotating file (`LOG_FILE`, default `logs/app.log`,
  5MB × 3 backups); level is configurable via `LOG_LEVEL`. `OpenAIService`
  logs request/stream start and finish, elapsed time, and token usage (from
  the Responses API's `usage` field) at INFO; `ChatService` logs each user
  prompt at INFO and rejected-input at WARNING; provider/auth/rate-limit
  failures log at ERROR with elapsed time. API keys are redacted from every
  log line by `RedactingFormatter` regardless of level.

## Related projects

These repositories together make up an agentic commerce suite: a commerce platform, storefronts, an SAP Commerce integration, and AI assistants that shop through governed APIs.

| Repository | What it is |
|---|---|
| [EComProject](https://github.com/AkshayaKumarBehera/EComProject) | Headless, multi-store, multi-country commerce platform (Spring Boot, Angular, PostgreSQL) with REST and GraphQL APIs |
| [sap-commerce-customisations](https://github.com/AkshayaKumarBehera/sap-commerce-customisations) | SAP Commerce 2211 extensions and an agentic storefront service over OCC |
| [akkicsb2c](https://github.com/AkshayaKumarBehera/akkicsb2c) | B2C Composable Storefront (Spartacus 2211) with an AI shopping assistant |
| [akkicsb2b](https://github.com/AkshayaKumarBehera/akkicsb2b) | B2B Composable Storefront (Spartacus 2211) with an AI buying assistant |
| [omniroute-mcp](https://github.com/AkshayaKumarBehera/omniroute-mcp) | TypeScript client, CLI and MCP server for the OmniRoute AI gateway |
| [akkiai-streamlit-chatbot](https://github.com/AkshayaKumarBehera/akkiai-streamlit-chatbot) | Multi-user Streamlit chatbot with persistent Postgres chat history |

## Author

**Akshaya Kumar Behera**, Full Stack and Enterprise Commerce Architect (Java, Angular, SAP Commerce). [GitHub profile](https://github.com/AkshayaKumarBehera)

## License

Released under the [MIT License](LICENSE). Copyright © 2026 Akshaya Kumar Behera.
You may use, copy, modify and distribute the code, as long as the copyright and licence notice are kept.
