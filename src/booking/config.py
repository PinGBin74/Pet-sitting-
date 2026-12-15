"""Service settings read from environment variables and the optional .env file.

Every variable is validated at startup: a wrong value stops the service with a
message that names the variable, instead of failing later on the first request.
"""

from functools import lru_cache
from secrets import token_urlsafe
from typing import Literal

from pydantic import (
    AmqpDsn,
    Field,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEVELOPMENT_JWT_SECRET = token_urlsafe(48)

type LogLevel = Literal["debug", "info", "warning", "error"]
type Environment = Literal["development", "test", "production"]


class ConfigurationError(Exception):
    """Settings are missing or invalid. The message never contains the values."""


class Settings(BaseSettings):
    """Variables are documented in .env.example; names are case-insensitive."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",
        frozen=True,
    )

    port: int = Field(default=8080, ge=1, le=65535)
    log_level: LogLevel = "info"
    environment: Environment = "development"
    app_version: str = Field(default="0.0.0-dev", min_length=1)
    database_url: PostgresDsn = Field(repr=False)
    create_pool_on_startup: bool = True

    # Broker and cache (ЛР 6А). Required, no defaults, for the same reason as
    # DATABASE_URL: a forgotten address must stop the start, not point at
    # localhost. Neither is connected at startup: both are non-essential, and
    # the API must start and serve bookings while they are down.
    broker_url: AmqpDsn = Field(repr=False)
    cache_url: RedisDsn = Field(repr=False)

    # Mail is used by the worker only, and it is non-essential: a wrong address
    # shows up as failed deliveries, retries and dead letters, not as a service
    # that does not start. Hence defaults, pointing at the development stub.
    smtp_host: str = Field(default="mailpit", min_length=1)
    smtp_port: int = Field(default=1025, ge=1, le=65535)

    # Delivery and cache parameters; reasons in docs/architecture/async-decisions.md.
    notification_max_attempts: int = Field(default=3, ge=1, le=10)
    hosts_cache_ttl_seconds: int = Field(default=5, ge=0, le=300)
    processed_events_ttl_hours: int = Field(default=24, ge=1, le=168)
    processing_lease_seconds: int = Field(default=60, ge=10, le=600)
    # Browser origins allowed to call the API (the LR 8 client). JSON list in the
    # environment: CORS_ALLOWED_ORIGINS='["https://app.example.org"]'.
    cors_allowed_origins: list[str] = Field(default=["http://localhost:5173"])

    @field_validator("cors_allowed_origins")
    @classmethod
    def _explicit_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            if origin == "*" or not origin.startswith(("http://", "https://")):
                raise ValueError("list explicit origins like https://host:port, not '*'")
        return origins

    jwt_secret: SecretStr = Field(
        default=SecretStr(_DEVELOPMENT_JWT_SECRET), repr=False, validate_default=True
    )

    @field_validator("jwt_secret")
    @classmethod
    def _jwt_secret(cls, value: SecretStr, info: ValidationInfo) -> SecretStr:
        secret = value.get_secret_value()
        if len(secret) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 characters")
        if info.data.get("environment") == "production" and secret == _DEVELOPMENT_JWT_SECRET:
            raise ValueError("JWT_SECRET must be explicitly configured in production")
        return value

    @field_validator("log_level", "environment", mode="before")
    @classmethod
    def _lowercase(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value


def describe_errors(error: ValidationError) -> str:
    """List invalid variables without their values: a value may be a secret."""
    lines = []
    for item in error.errors():
        variable = ".".join(str(part) for part in item["loc"]).upper()
        lines.append(f"  {variable}: {item['msg']}")
    return "Invalid configuration:\n" + "\n".join(lines)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Read and validate settings once per process."""
    try:
        return Settings()  # type: ignore[call-arg]  # values come from the environment
    except ValidationError as error:
        # `from None`: the original error text includes the rejected values.
        raise ConfigurationError(describe_errors(error)) from None
