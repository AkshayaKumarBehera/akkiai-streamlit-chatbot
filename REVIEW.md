# Production Readiness Review

Scope: the whole app as it stands — Streamlit UI, `ChatService`/`OpenAIService`,
Postgres-backed conversation + auth persistence, Docker/deployment. Findings
are graded **Fixed** (done in this pass — see the diff), **Recommended**
(real, worth doing, deliberately not done unilaterally because it's a
product/infra decision or too large to bundle here), or **Acceptable** (a
tradeoff that's fine for this project's actual scope, called out so it reads
as a decision rather than an oversight).

## Architecture — strong

Protocol-based DI throughout (`LLMClient`, `ConversationStore`,
`ConversationRepository`, `AuthRepository`), enforced by import direction
rather than convention: `services/*.py` never imports `streamlit`,
`ui/*.py` is where the one seam per concern lives (`ui/state.py` for
persistence, `ui/auth_view.py` for session). `ChatService` stays
provider- and database-agnostic; swapping OpenAI for another LLM, or Postgres
for something else, touches one file each, not a spray of call sites. This
is the one dimension I'd call unambiguously production-grade already — it's
also *why* several of the fixes below were small, contained diffs instead of
cross-cutting changes.

**Recommended**: no type checker (mypy/pyright) is configured — `ruff` lints
but doesn't verify types, and this codebase has consistent enough type hints
that mypy would likely catch real bugs for very little setup cost. Not
added here — picking strictness level (`strict = true` vs. gradual) is a
team-taste call worth making deliberately.

## Code quality — good, with one real duplication bug

**Fixed**: `render_sidebar` and `render_chat` each independently called
`store.load()` at the top — two Postgres round-trips per Streamlit rerun for
identical data, on *every* interaction (moving the temperature slider, not
just sending a message). Fixed by loading once in `app.py` and passing the
result down; see "Performance" below for the full detail — same fix serves
both dimensions.

**Acceptable**: `PostgresConversationRepository`/`PostgresAuthRepository`
duplicate a little SQL-cursor boilerplate (`with self._pool.connection() as
conn, conn.cursor() as cur:` repeated per method). A query-helper wrapper
would remove a few lines per method at the cost of another layer of
indirection between "the SQL" and "the file" — for two files at this size,
worse trade than it sounds.

## Performance

**Fixed**: the duplicate-load bug above. Also **Fixed**: no automated way to
catch this class of regression before now — the new CI workflow (see
"CI/CD") runs the full suite on every push, and the sidebar/chat-view
signature change makes the "load once, pass it down" contract explicit in
the function signatures rather than implicit in caller discipline.

**Recommended**: `list_summaries()`/`search()` re-query Postgres on every
sidebar render (i.e. every rerun) with no caching — fine at dozens of
conversations, would want `st.cache_data` with a short TTL, invalidated on
write, before it scaled to hundreds. Not done here: the invalidation-on-write
wiring touches every mutating method on `SessionStateStore`, and "how stale
is acceptable" is a product call, not an engineering default.

**Acceptable**: connection pool is `min_size=1, max_size=5` — plenty for a
single-instance deployment; revisit alongside any horizontal-scaling move
(see "Scalability").

## Security

**Fixed**: login had zero brute-force protection — any number of password
guesses against a known username, no cooldown, nothing logged beyond a
per-attempt WARNING. Added a persisted, exponentially-backing-off lockout
(5 free attempts, then 30s/60s/120s/… capped at 15 minutes, tracked on the
`users` row, reset on successful login) — see `services/auth_service.py` and
the new `failed_attempts`/`locked_until` columns. Chose backoff over a hard
lockout deliberately: a permanent-until-admin-intervention lockout is itself
a denial-of-service vector against a *known* username, which is worse than
what it prevents.

**Confirmed already solid, no change needed**:
- All SQL is parameterized (`%s` placeholders) — no injection surface found
  across either repository file.
- Passwords: bcrypt, never logged, capped at bcrypt's 72-byte limit,
  identical error message for "unknown user" vs. "wrong password" (blocks
  username enumeration via the login form) — this was already right as of
  prompt 13.
- `RedactingFormatter` strips `sk-...` patterns from every log line
  regardless of level or which logger emitted it (the cross-logger fix from
  prompt 10).
- Chat content renders via `st.markdown` with HTML disabled by default — no
  stored-XSS path through assistant/user message content found. The one
  place raw content reaches an HTML string (`ui/chat_view.py`'s copy
  button) already escapes it correctly via `json.dumps`, not string
  interpolation.
- Docker image runs as a non-root user (`appuser`, prompt 16).

**Recommended, not done**:
- **No session expiry.** `st.session_state[_USER_KEY]` persists for as long
  as the Streamlit process keeps that session alive — there's no idle
  timeout or absolute session lifetime. Adding one means deciding a policy
  (idle vs. absolute, how long) — a product call, not a default I should
  set unilaterally.
- **No password reset / forgot-password flow.** A user who forgets their
  password has no self-service recovery path today. This needs an email
  provider decision (which service, from-address, template) before it can
  be built at all — flagging it here rather than half-building it without
  that piece.
- **No per-user chat rate limiting.** A logged-in user can send messages as
  fast as the UI allows, with no throttle — `MAX_RETRIES`/`MAX_TOKENS` bound
  *cost per request*, nothing bounds *request frequency*. Worth a decision
  on limits (per-minute? per-day token budget?) before implementing —
  guessing a number here would be worse than not guessing.
- **Dependencies are unpinned** (`>=` only, no upper bounds, no lockfile) —
  a `pip install` today and one six months from now can resolve to different
  transitive versions. Recommend `pip-compile` (pip-tools) or `uv lock` for
  a committed lockfile; not added here since the tooling choice affects the
  whole team's workflow, not just this file.

## Scalability

Already documented candidly in the README rather than glossed over:
`st.session_state`-based auth is correct for a single-server deployment and
would *not* survive a multi-replica deployment without sticky sessions or an
external session store (Redis, etc.). That's the actual scaling ceiling of
this architecture as built, not a bug — worth restating here because
"Scalability" was asked as its own review dimension: the honest answer is
*this app scales vertically, not horizontally, without further work*, and
that further work (external session store) is a real architectural addition,
not a config flag.

**Recommended**: if horizontal scaling becomes a real requirement, the
lowest-risk path is moving session state to Redis (or Postgres itself, given
it's already a dependency) behind the same `ConversationStore`-style
seam this app already uses for everything else — the pattern's proven out
three times now (conversation persistence, auth, and now this).

## Maintainability

Consistently high throughout: every prompt in this project's history that
introduced a naming/architecture mismatch got resolved deliberately (renamed
in place, or explained-and-kept, per explicit user choice) rather than left
inconsistent. Docstrings explain *why*, not *what*. The one file per concern
convention held up across 16 rounds of changes without drifting into a grab-bag
`utils.py`.

**Recommended**: no `CHANGELOG.md` and no `LICENSE`. The license is a
copyright-holder decision (MIT vs. Apache-2.0 vs. proprietary have different
legal consequences) — flagging it rather than picking one for you.

## Testing

Strong for what's unit-testable: `ChatService`, `OpenAIService` (blocking +
streaming, every mapped error), `AuthService`, `ConversationManager`,
`Config`, the logger, `SessionStateStore`, and the UI logic extracted into
`ui/formatters.py` all have real tests against fakes/mocks, configured with a
90%-of-testable-surface coverage gate (prompt 15).

**Fixed**: the one gap explicitly flagged as a "known gap" in every prior
prompt's summary — zero tests against a *real* Postgres, meaning the
`user_id`-scoping SQL (the actual mechanism behind "user-specific chat
history" and cross-user data isolation) was never verified against a real
database, only reasoned about. Added a small integration test file that
verifies the security-critical property directly — user A cannot load,
list, search, or delete user B's conversations — skipped automatically when
no reachable Postgres is configured, so local `pytest` runs are unaffected
and CI (which now provisions one) exercises it for real.

**Acceptable**: `ui/chat_view.py`/`ui/sidebar.py`/`ui/auth_view.py`'s
Streamlit-widget orchestration still has no automated coverage —
`streamlit.testing.v1.AppTest` would close this, but it's an integration-test
investment (spinning up simulated app runs, asserting on rendered widget
trees) beyond what "generate unit tests" (prompt 15) asked for. Worth
raising as a distinct follow-up, not silently bundling into this pass.

## Deployment

Covered fully in `DEPLOYMENT.md` (prompt 16) — Docker, all four target
platforms, secrets management. One honest caveat already documented there
and worth restating: I flagged Streamlit Community Cloud's
secrets-as-env-vars behavior as "verify against current docs" rather than
asserting it with false confidence, since it's the one platform detail in
this project I have no way to test directly.

## CI/CD — the one dimension that had *nothing*

**Fixed**: there was no CI pipeline at all — 43 files of changes across this
entire project have existed only as uncommitted working-tree state, with
`ruff` and `pytest` runnable locally but nothing enforcing either on push or
PR. Added `.github/workflows/ci.yml`: lint (`ruff check`) + full test suite
with coverage gate, against a real Postgres service container (which is
also what the new integration tests run against). This is the single
highest-leverage fix in this review — every other finding here was caught by
a human (me) reading the code; a CI gate is what keeps the *next* change from
needing the same kind of manual audit.

**Recommended, not done**: no CD (auto-deploy) stage — wiring one up means
picking a target from `DEPLOYMENT.md`'s four options and provisioning real
cloud credentials as GitHub Actions secrets, which isn't something to do
without you choosing the target first.

---

## Priority order, if picking where to go next

1. **Session expiry policy** — currently the largest gap between "what
   authentication means" and "what's actually enforced."
2. **Dependency lockfile** — protects every other fix in this review from
   silently regressing via an unrelated `pip install`.
3. **Per-user rate limiting** — the actual cost-control gap now that the app
   is multi-user.
4. **Password reset flow** — needed before this could have real users, not
   before it could have a demo.
5. **CD stage** — once you've picked a deployment target to commit to.
