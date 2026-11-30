from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

TEST_JWT_SECRET = "test-only-signing-key-not-for-production-1234567890"


def test_production_cors_requires_explicit_non_local_origins() -> None:
    with pytest.raises(ValidationError, match="explicit origins"):
        Settings(
            database_url="postgresql+asyncpg://user:password@db:5432/breach_files",
            jwt_secret_key=TEST_JWT_SECRET,
            app_env="production",
            cors_origins=["*"],
        )

    with pytest.raises(ValidationError, match="localhost"):
        Settings(
            database_url="postgresql+asyncpg://user:password@db:5432/breach_files",
            jwt_secret_key=TEST_JWT_SECRET,
            app_env="production",
            cors_origins=["http://localhost:3000"],
        )

    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(
            database_url="postgresql+asyncpg://user:password@db:5432/breach_files",
            jwt_secret_key=TEST_JWT_SECRET,
            app_env="production",
            cors_origins=["http://competition.example"],
        )


def test_explicit_https_production_origin_is_normalized() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://user:password@db:5432/breach_files",
        jwt_secret_key=TEST_JWT_SECRET,
        app_env="production",
        cors_origins=["https://competition.example/"],
    )

    assert settings.cors_origins == ["https://competition.example"]


def test_jwt_signing_secret_must_be_at_least_32_bytes() -> None:
    with pytest.raises(ValidationError, match="32"):
        Settings(
            database_url="******db:5432/breach_files",
            jwt_secret_key="too-short",
        )
