"""Official Groq Python SDK client wrapper for RepoLens AI.

Loads ``GROQ_API_KEY`` and ``GROQ_MODEL`` from ``.env`` (without overriding
already-set environment variables), never prints or exposes API keys, and maps
SDK errors to clear domain exceptions.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GROQ_TEMPERATURE = 0.1
DEFAULT_GROQ_MAX_TOKENS = 1024
DEFAULT_GROQ_TIMEOUT_SECONDS = 30.0


class GroqServiceError(Exception):
    """Base exception for Groq LLM client errors."""


class GroqConfigError(GroqServiceError):
    """Raised when Groq configuration (such as GROQ_API_KEY) is missing or invalid."""


class GroqAuthError(GroqServiceError):
    """Raised when Groq authentication fails (invalid or revoked API key)."""


class GroqRateLimitError(GroqServiceError):
    """Raised when Groq API rate limits are exceeded."""


class GroqTimeoutError(GroqServiceError):
    """Raised when a Groq API request times out."""


class GroqAPIError(GroqServiceError):
    """Raised for other Groq API or network failures."""


def _sanitize_error_message(message: str, api_key: str) -> str:
    """Redact API key values if they ever appear inside an error message."""
    if api_key and api_key in message:
        return message.replace(api_key, "[REDACTED]")
    return message


@dataclass(frozen=True)
class GroqConfig:
    """Configuration for connecting to the Groq Chat Completions API."""

    api_key: str = field(repr=False)
    model: str = DEFAULT_GROQ_MODEL
    temperature: float = DEFAULT_GROQ_TEMPERATURE
    max_tokens: int = DEFAULT_GROQ_MAX_TOKENS
    timeout_seconds: float = DEFAULT_GROQ_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        if not isinstance(self.api_key, str) or not self.api_key.strip():
            raise GroqConfigError("GROQ_API_KEY must be set to a non-empty value.")
        if not isinstance(self.model, str) or not self.model.strip():
            raise GroqConfigError("GROQ_MODEL must be a non-empty string.")
        if not (0.0 <= self.temperature <= 2.0):
            raise GroqConfigError("temperature must be between 0.0 and 2.0.")
        if self.max_tokens < 1:
            raise GroqConfigError("max_tokens must be at least 1.")
        if self.timeout_seconds <= 0:
            raise GroqConfigError("timeout_seconds must be greater than 0.")

    @classmethod
    def from_env(
        cls,
        env_path: str | Path | None = None,
        *,
        model_override: str | None = None,
    ) -> GroqConfig:
        """Load Groq configuration from ``.env`` and process environment variables."""
        if env_path is not None:
            load_dotenv(dotenv_path=Path(env_path), override=False)
        else:
            load_dotenv(override=False)

        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if not api_key:
            raise GroqConfigError(
                "GROQ_API_KEY is not set. Add it to your local .env file."
            )

        model = (
            model_override.strip()
            if model_override and model_override.strip()
            else os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip()
            or DEFAULT_GROQ_MODEL
        )

        raw_temp = os.getenv("GROQ_TEMPERATURE") or os.getenv("LLM_TEMPERATURE")
        raw_max_tokens = os.getenv("GROQ_MAX_TOKENS") or os.getenv("LLM_MAX_TOKENS")
        raw_timeout = os.getenv("GROQ_TIMEOUT_SECONDS")

        try:
            temperature = float(raw_temp) if raw_temp else DEFAULT_GROQ_TEMPERATURE
            max_tokens = int(raw_max_tokens) if raw_max_tokens else DEFAULT_GROQ_MAX_TOKENS
            timeout_seconds = (
                float(raw_timeout) if raw_timeout else DEFAULT_GROQ_TIMEOUT_SECONDS
            )
        except ValueError as exc:
            raise GroqConfigError(f"Invalid numeric Groq environment setting: {exc}") from exc

        return cls(
            api_key=api_key,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )


class GroqLLMClient:
    """Thin, safe wrapper around the official Groq Python SDK."""

    def __init__(
        self,
        config: GroqConfig | None = None,
        client: Any | None = None,
    ) -> None:
        self.config = config or GroqConfig.from_env()
        self._client = client

    def _get_client(self) -> Any:
        """Lazily initialize the official ``groq.Groq`` client."""
        if self._client is None:
            try:
                from groq import Groq

                self._client = Groq(
                    api_key=self.config.api_key,
                    timeout=self.config.timeout_seconds,
                )
            except Exception as exc:
                msg = _sanitize_error_message(str(exc), self.config.api_key)
                raise GroqAPIError(f"Failed to initialize Groq client: {msg}") from exc
        return self._client

    def list_available_models(self) -> list[str]:
        """Return sorted model IDs currently available from the Groq API."""
        client = self._get_client()
        try:
            response = client.models.list()
            return sorted(
                item.id for item in getattr(response, "data", []) if getattr(item, "id", None)
            )
        except Exception as exc:
            raise self._map_exception(exc) from exc

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Send a system and user prompt to Groq and return the generated text."""
        if not isinstance(user_prompt, str) or not user_prompt.strip():
            raise GroqConfigError("user_prompt must be a non-empty string.")

        client = self._get_client()
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        try:
            completion = client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
            )
        except Exception as exc:
            raise self._map_exception(exc) from exc

        choices = getattr(completion, "choices", None) or []
        if not choices:
            raise GroqAPIError("Groq returned an empty response with no choices.")

        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            raise GroqAPIError("Groq returned an empty completion message.")

        return content.strip()

    def _map_exception(self, exc: Exception) -> GroqServiceError:
        """Translate Groq SDK exceptions into sanitized domain exceptions."""
        sanitized = _sanitize_error_message(str(exc), self.config.api_key)
        exc_name = type(exc).__name__.lower()

        if "authentication" in exc_name or "permissiondenied" in exc_name:
            return GroqAuthError(f"Groq authentication failed: {sanitized}")
        if "ratelimit" in exc_name:
            return GroqRateLimitError(f"Groq rate limit exceeded: {sanitized}")
        if "timeout" in exc_name:
            return GroqTimeoutError(f"Groq request timed out: {sanitized}")

        status_code = getattr(exc, "status_code", None)
        if status_code in (401, 403):
            return GroqAuthError(f"Groq authentication failed: {sanitized}")
        if status_code == 429:
            return GroqRateLimitError(f"Groq rate limit exceeded: {sanitized}")
        if status_code == 408:
            return GroqTimeoutError(f"Groq request timed out: {sanitized}")

        return GroqAPIError(f"Groq API request failed: {sanitized}")
