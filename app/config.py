"""Environment-backed configuration with no import-time side effects."""

import re
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from argon2 import Type, extract_parameters
from pydantic import (
    Field,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

_KEYS = (
    "sarvam_api_key_llm",
    "sarvam_api_key_voice",
    "sarvam_api_key_doc",
    "usage_db_key",
    "admin_password_hash",
    "admin_totp_secret",
)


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

    app_env: Literal["development", "test", "staging", "production"] = "development"
    kavach_secrets_dir: Path | None = None
    sarvam_api_key_llm: SecretStr | None = Field(default=None, repr=False, exclude=True)
    sarvam_api_key_voice: SecretStr | None = Field(default=None, repr=False, exclude=True)
    sarvam_api_key_doc: SecretStr | None = Field(default=None, repr=False, exclude=True)
    usage_db_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    admin_issuer: str | None = None
    admin_subject: str | None = Field(default=None, repr=False, exclude=True)
    admin_password_hash: SecretStr | None = Field(default=None, repr=False, exclude=True)
    admin_totp_secret: SecretStr | None = Field(default=None, repr=False, exclude=True)
    mock_tts: bool = True
    enable_cache: bool = True
    cache_ttl_seconds: PositiveInt = 300
    cache_max_bytes: PositiveInt = 16 * 1024 * 1024
    document_timeout_seconds: PositiveFloat = 120.0
    document_poll_seconds: PositiveFloat = 3.0
    requests_per_minute: PositiveInt = 30
    daily_credit_limit: NonNegativeInt = 500
    usage_db: Path = Path("data/kavach.sqlite3")

    @model_validator(mode="before")
    @classmethod
    def mounted_keys(cls, values: dict[str, object]) -> dict[str, object]:
        """An explicit vault mount is authoritative, including when a key is withdrawn."""
        folder = values.get("kavach_secrets_dir")
        if not isinstance(folder, (str, Path)):
            return values
        root = Path(folder)
        if not root.is_absolute() or not root.is_dir():
            raise ValueError("Expected an absolute secrets directory")
        resolved = dict(values)
        for name in _KEYS:
            try:
                resolved[name] = (root / name.upper()).read_text(encoding="utf-8").strip() or None
            except FileNotFoundError:
                resolved[name] = None
            except (OSError, UnicodeError):
                raise ValueError("Unable to read a mounted credential") from None
        return resolved

    @model_validator(mode="after")
    def check_security(self) -> Self:
        """Reject ambiguous access rules and accidental reuse of a service key."""
        if self.usage_db_key is not None:
            secret = self.usage_db_key.get_secret_value()
            if len(secret.strip()) < 32 or self.usage_db_key in (
                self.sarvam_api_key_llm,
                self.sarvam_api_key_voice,
                self.sarvam_api_key_doc,
            ):
                raise ValueError("Use an independent database key of at least 32 characters")
        if self.admin_issuer is not None or self.admin_subject is not None:
            issuer = urlsplit(self.admin_issuer or "")
            if not (
                issuer.scheme == "https"
                and issuer.hostname
                and not issuer.username
                and not issuer.query
                and not issuer.fragment
                and self.admin_subject
                and self.admin_subject.strip()
            ):
                raise ValueError("Set both the exact HTTPS issuer and operator subject")
        if self.admin_password_hash is not None or self.admin_totp_secret is not None:
            if self.admin_subject or not self.admin_password_hash or not self.admin_totp_secret:
                raise ValueError("Choose one operator sign-in method and configure both factors")
            if self.usage_db_key is None or self.admin_totp_secret in (
                self.usage_db_key,
                self.sarvam_api_key_llm,
                self.sarvam_api_key_voice,
                self.sarvam_api_key_doc,
            ):
                raise ValueError("Operator sign-in requires independent TOTP and storage keys")
            params = extract_parameters(self.admin_password_hash.get_secret_value())
            if not (
                params.type == Type.ID
                and params.version == 19
                and 19456 <= params.memory_cost <= 131072
                and 2 <= params.time_cost <= 6
                and 1 <= params.parallelism <= 8
                and params.salt_len >= 16
                and params.hash_len >= 16
                and re.fullmatch(r"[A-Z2-7]{32}", self.admin_totp_secret.get_secret_value())
            ):
                raise ValueError("Use app.setup_operator to create the operator credentials")
        return self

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
