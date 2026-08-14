"""Config is a pydantic-settings BaseSettings, which by default reads a real
`.env` file and real OS env vars — both would make these tests
environment-dependent if left alone. Every test here either constructs
`Config` directly with `_env_file=None` (skip the .env file for this
instance) or, for `get_config()`, uses `monkeypatch.chdir` to an empty
`tmp_path` so there's no `.env` to find — combined with clearing the relevant
env vars, so results only ever depend on what each test explicitly sets.
"""

import pytest
from pydantic import ValidationError

from config.config import Config, get_config
from utils.exceptions import ConfigurationError

_ENV_VARS = [
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "MODEL_NAME",
    "TEMPERATURE",
    "MAX_TOKENS",
    "LOG_LEVEL",
    "LOG_FILE",
    "DATABASE_URL",
]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in _ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def test_missing_api_key_raises_validation_error():
    with pytest.raises(ValidationError):
        Config(_env_file=None)


def test_defaults_applied_when_only_required_field_given():
    config = Config(_env_file=None, openai_api_key="sk-test")

    assert config.openai_model == "gpt-4.1"
    assert config.temperature == 0.7
    assert config.max_tokens == 1024
    assert config.log_level == "INFO"
    assert config.max_retries == 3


def test_openai_model_alias_accepts_legacy_model_name_env_var(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "gpt-5")

    config = Config(_env_file=None, openai_api_key="sk-test")

    assert config.openai_model == "gpt-5"


def test_openai_model_env_var_takes_precedence_over_legacy_alias(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-5")
    monkeypatch.setenv("MODEL_NAME", "gpt-4.1")

    config = Config(_env_file=None, openai_api_key="sk-test")

    assert config.openai_model == "gpt-5"


def test_invalid_log_level_rejected():
    with pytest.raises(ValidationError):
        Config(_env_file=None, openai_api_key="sk-test", log_level="VERBOSE")


def test_temperature_out_of_range_rejected():
    with pytest.raises(ValidationError):
        Config(_env_file=None, openai_api_key="sk-test", temperature=5.0)


def test_max_retries_below_zero_rejected():
    with pytest.raises(ValidationError):
        Config(_env_file=None, openai_api_key="sk-test", max_retries=-1)


def test_get_config_wraps_missing_key_as_configuration_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    get_config.cache_clear()

    try:
        with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
            get_config()
    finally:
        get_config.cache_clear()


def test_get_config_wraps_invalid_value_as_configuration_error(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("TEMPERATURE", "999")
    get_config.cache_clear()

    try:
        with pytest.raises(ConfigurationError, match="Invalid configuration"):
            get_config()
    finally:
        get_config.cache_clear()


def test_get_config_succeeds_and_is_cached(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    get_config.cache_clear()

    try:
        first = get_config()
        second = get_config()
        assert first is second
        assert first.openai_api_key == "sk-test"
    finally:
        get_config.cache_clear()
