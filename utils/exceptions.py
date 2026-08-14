"""Domain error hierarchy. Callers catch by meaning, not by SDK exception names."""


class LLMError(Exception):
    """Base for every error the LLM boundary can raise."""


class ConfigurationError(LLMError):
    """Required config missing or invalid — should surface before a chat ever starts."""


class RateLimitExceeded(LLMError):
    """Provider rejected the request due to rate limiting, after retries were exhausted."""


class ProviderUnavailable(LLMError):
    """Transient network/connection/5xx failure, after retries were exhausted."""


class AuthenticationFailed(LLMError):
    """Provider rejected the API key. Not retried — retrying won't fix a bad key."""


class InputTooLong(LLMError):
    """User turn exceeded `settings.max_input_chars` — rejected before it reaches the provider."""
