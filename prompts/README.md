# prompts/

Prompt text lives here, separate from Python, so it can be edited without
touching code and diffed cleanly in review.

- `system_prompt.txt` — the default system prompt. Currently `config/config.py`
  hardcodes its default and lets `SYSTEM_PROMPT` in `.env` override it; this file
  is the human-editable source of that same text. Point `Config.system_prompt`
  at it (e.g. `Field(default_factory=lambda: Path("prompts/system_prompt.txt").read_text())`)
  if you want the file, not the env var, to be the source of truth.
- Add one `.txt` file per prompt variant as the app grows (e.g. a stricter
  persona, a summarization prompt for trimming history) — keep each prompt
  self-contained so `services/chat_service.py` can load it by name.
