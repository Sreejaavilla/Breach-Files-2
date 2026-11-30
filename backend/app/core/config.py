from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.core.security import validate_cors_origins


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: SecretStr
    migration_database_url: SecretStr | None = None
    jwt_secret_key: SecretStr = Field(min_length=32)
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    @field_validator("database_url", mode="before")
    @classmethod
    def require_async_postgresql_url(cls, value: object) -> object:
        raw_url = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw_url, str):
            raise ValueError("DATABASE_URL must be a PostgreSQL asyncpg connection URL")

        parsed = urlsplit(raw_url)
        if parsed.scheme != "postgresql+asyncpg" or not parsed.hostname:
            raise ValueError(
                "DATABASE_URL must use the postgresql+asyncpg:// scheme and include a host"
            )
        return value

    @field_validator("migration_database_url", mode="before")
    @classmethod
    def require_async_migration_postgresql_url(cls, value: object) -> object:
        if value is None:
            return None
        raw_url = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw_url, str):
            raise ValueError("MIGRATION_DATABASE_URL must be a PostgreSQL asyncpg connection URL")

        parsed = urlsplit(raw_url)
        if parsed.scheme != "postgresql+asyncpg" or not parsed.hostname:
            raise ValueError(
                "MIGRATION_DATABASE_URL must use the postgresql+asyncpg:// scheme and include a host"
            )
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def require_strong_jwt_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 UTF-8 bytes")
        return value

    @field_validator("log_level")
    @classmethod
    def require_valid_log_level(cls, value: str) -> str:
        import logging

        if value.upper() not in logging.getLevelNamesMapping():
            raise ValueError("LOG_LEVEL must be a valid Python logging level")
        return value.upper()

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def validate_cors_configuration(self) -> Settings:
        self.cors_origins = validate_cors_origins(
            self.cors_origins,
            environment=self.app_env,
        )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
