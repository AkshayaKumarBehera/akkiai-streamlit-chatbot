"""Startup config. Validated once, here — nothing downstream re-checks env vars."""

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from utils.exceptions import ConfigurationError


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = Field(..., description="Required. From platform.openai.com.")
    openai_model: str = Field(
        default="gpt-4.1",
        validation_alias=AliasChoices("OPENAI_MODEL", "MODEL_NAME"),
        description="e.g. gpt-4.1 or gpt-5. MODEL_NAME is accepted as a legacy alias.",
    )
    system_prompt: str = Field(default="You are a helpful, concise assistant.")
    max_history_turns: int = Field(default=20, ge=1, description="Messages kept in context, excluding the system prompt.")
    max_input_chars: int = Field(default=4000, ge=1, description="Hard cap on a single user turn.")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, ge=1, description="Upper bound on tokens generated per reply.")
    request_timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=3, ge=0)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(default="INFO")
    log_file: str = Field(default="logs/app.log", description="Rotating log file path.")
    database_url: str = Field(
        default="postgresql://chatbot:chatbot@localhost:5432/chatbot",
        description="Postgres connection string. Matches docker-compose.yml's defaults.",
    )


@lru_cache
def get_config() -> Config:
    """Loaded once per process; Streamlit reruns the script but not the module import.

    Raises `ConfigurationError` with a specific, human-readable message — never a
    raw pydantic `ValidationError` — so a missing or invalid `.env` fails with an
    actionable message instead of a stack trace.
    """
    try:
        return Config()  # type: ignore[call-arg]  # values come from env/.env
    except ValidationError as exc:
        missing = [str(err["loc"][0]).upper() for err in exc.errors() if err["type"] == "missing"]
        if missing:
            raise ConfigurationError(
                f"Missing required environment variable(s): {', '.join(missing)}. "
                "Copy .env.example to .env and set them."
            ) from exc
        details = "; ".join(f"{err['loc'][0]}: {err['msg']}" for err in exc.errors())
        raise ConfigurationError(f"Invalid configuration — {details}") from exc
