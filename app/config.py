"""Environment-backed configuration with no import-time side effects."""

from pathlib import Path

from pydantic import NonNegativeInt, PositiveFloat, PositiveInt, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Load environment variables over UTF-8 .env values at application startup.

    Credentials are optional until their corresponding service is called.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        frozen=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )

    app_env: str = "development"
    sarvam_api_key_llm: SecretStr | None = None
    sarvam_api_key_voice: SecretStr | None = None
    sarvam_api_key_doc: SecretStr | None = None
    mock_tts: bool = True
    enable_cache: bool = True
    cache_ttl_seconds: PositiveInt = 300
    cache_max_bytes: PositiveInt = 16 * 1024 * 1024
    document_timeout_seconds: PositiveFloat = 120.0
    document_poll_seconds: PositiveFloat = 3.0
    requests_per_minute: PositiveInt = 30
    daily_credit_limit: NonNegativeInt = 500
    usage_db: Path = Path("data/kavach.sqlite3")

    @field_validator("sarvam_api_key_llm", "sarvam_api_key_voice", "sarvam_api_key_doc")
    @classmethod
    def validate_key(cls, value: SecretStr | None) -> SecretStr | None:
        """Treat blank keys as missing and reject invalid HTTP header values."""
        if value is None:
            return None
        key = value.get_secret_value().strip()
        if not key:
            return None
        if not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("Expected a printable API key without spaces")
        return SecretStr(key)
