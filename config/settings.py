"""Startup config. Validated once, here — nothing downstream re-checks env vars."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = Field(..., description="Required. From platform.openai.com.")
    model_name: str = Field(default="gpt-4.1", description="e.g. gpt-4.1 or gpt-5")
    system_prompt: str = Field(default="You are a helpful, concise assistant.")
    max_history_turns: int = Field(default=20, ge=1, description="Messages kept in context, excluding the system prompt.")
    max_input_chars: int = Field(default=4000, ge=1, description="Hard cap on a single user turn.")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    request_timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=3, ge=0)


@lru_cache
def get_settings() -> Settings:
    """Loaded once per process; Streamlit reruns the script but not the module import."""
    return Settings()  # type: ignore[call-arg]  # values come from env/.env
