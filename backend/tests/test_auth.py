from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import TypeVar

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db_session
from app.main import app
from app.models import Participant, User

T = TypeVar("T")
ACCOUNT = {
    "email": "  Investigator@Example.COM  ",
    "password": "a-strong-test-password",
    "display_name": "  Test Investigator  ",
    "institution": "  Example Institute  ",
}
TEST_TABLES = [User.__table__, Participant.__table__]


@pytest.fixture
def auth_harness(
    tmp_path,
) -> Callable[[Callable[[AsyncClient, async_sessionmaker[AsyncSession]], Awaitable[T]]], T]:
    def run_scenario(
        scenario: Callable[
            [AsyncClient, async_sessionmaker[AsyncSession]],
            Awaitable[T],
        ],
    ) -> T:
        async def run() -> T:
            engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'auth.sqlite'}")
            session_factory = async_sessionmaker(
                engine,
                class_=AsyncSession,
                expire_on_commit=False,
            )
            async with engine.begin() as connection:
                await connection.run_sync(
                    lambda sync_connection: Base.metadata.create_all(
                        sync_connection,
                        tables=TEST_TABLES,
                    )
                )

            async def override_session():
                async with session_factory() as session:
                    yield session

            app.dependency_overrides[get_db_session] = override_session
            try:
                async with AsyncClient(
                    transport=ASGITransport(app=app),
                    base_url="http://testserver",
                ) as client:
                    return await scenario(client, session_factory)
            finally:
                app.dependency_overrides.pop(get_db_session, None)
                await engine.dispose()

        return asyncio.run(run())

    return run_scenario


def test_account_creation_normalizes_email_and_creates_participant(
    auth_harness,
) -> None:
    async def scenario(client: AsyncClient, _session_factory) -> None:
        response = await client.post("/api/v1/auth/register", json=ACCOUNT)

        assert response.status_code == 201
        account = response.json()
        assert account["user"]["email"] == "investigator@example.com"
        assert account["user"]["is_verified"] is False
        assert account["participant"]["display_name"] == "Test Investigator"
        assert account["participant"]["institution"] == "Example Institute"
        assert account["participant"]["investigator_id"].startswith("BF-")
        assert "password_hash" not in response.text
        assert "password" not in account["user"]

    auth_harness(scenario)


def test_account_creation_allows_omitting_institution(auth_harness) -> None:
    async def scenario(client: AsyncClient, _session_factory) -> None:
        response = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "another@example.com",
                "password": "another-strong-password",
                "display_name": "Another Investigator",
            },
        )

        assert response.status_code == 201
        assert response.json()["participant"]["institution"] is None

    auth_harness(scenario)


def test_duplicate_email_is_rejected_without_leaking_details(auth_harness) -> None:
    async def scenario(client: AsyncClient, _session_factory) -> None:
        first = await client.post("/api/v1/auth/register", json=ACCOUNT)
        duplicate = await client.post(
            "/api/v1/auth/register",
            json={**ACCOUNT, "email": "investigator@example.com"},
        )

        assert first.status_code == 201
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"] == "An account with this email already exists."

    auth_harness(scenario)


def test_password_is_argon2_hashed_and_not_stored_as_plaintext(auth_harness) -> None:
    async def scenario(client: AsyncClient, session_factory) -> None:
        response = await client.post("/api/v1/auth/register", json=ACCOUNT)
        assert response.status_code == 201

        async with session_factory() as session:
            user = await session.scalar(select(User))
            participant = await session.scalar(select(Participant))

        assert user is not None
        assert participant is not None
        assert user.password_hash.startswith("$argon2")
        assert user.password_hash != ACCOUNT["password"]
        assert participant.user_id == user.id

    auth_harness(scenario)


def test_successful_login_does_not_require_email_verification(auth_harness) -> None:
    async def scenario(client: AsyncClient, _session_factory) -> None:
        registered = await client.post("/api/v1/auth/register", json=ACCOUNT)
        assert registered.status_code == 201
        assert registered.json()["user"]["is_verified"] is False

        response = await client.post(
            "/api/v1/auth/login",
            json={"email": " INVESTIGATOR@example.com ", "password": ACCOUNT["password"]},
        )

        assert response.status_code == 200
        assert response.json()["token_type"] == "bearer"
        assert response.json()["expires_in"] == 1800
        assert response.json()["access_token"]

    auth_harness(scenario)


def test_incorrect_password_has_generic_login_failure(auth_harness) -> None:
    async def scenario(client: AsyncClient, _session_factory) -> None:
        await client.post("/api/v1/auth/register", json=ACCOUNT)
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "investigator@example.com", "password": "incorrect-password"},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password."

    auth_harness(scenario)


def test_inactive_account_cannot_log_in(auth_harness) -> None:
    async def scenario(client: AsyncClient, session_factory) -> None:
        registered = await client.post("/api/v1/auth/register", json=ACCOUNT)
        assert registered.status_code == 201

        async with session_factory() as session:
            user = await session.scalar(select(User))
            assert user is not None
            user.is_active = False
            await session.commit()

        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "investigator@example.com", "password": ACCOUNT["password"]},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password."

    auth_harness(scenario)


def test_me_returns_account_and_participant_for_valid_jwt(auth_harness) -> None:
    async def scenario(client: AsyncClient, _session_factory) -> None:
        await client.post("/api/v1/auth/register", json=ACCOUNT)
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "investigator@example.com", "password": ACCOUNT["password"]},
        )
        token = login.json()["access_token"]

        response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        account = response.json()
        assert account["user"]["email"] == "investigator@example.com"
        assert account["participant"]["investigator_id"].startswith("BF-")
        assert "password_hash" not in response.text

    auth_harness(scenario)


def test_expired_jwt_is_rejected_by_me(auth_harness) -> None:
    async def scenario(client: AsyncClient, _session_factory) -> None:
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {
                "sub": "d44e9fe0-3023-4ad3-9cb1-cba1a781b5de",
                "iat": now - timedelta(minutes=31),
                "exp": now - timedelta(minutes=1),
                "type": "access",
            },
            get_settings().jwt_secret_key.get_secret_value(),
            algorithm="HS256",
        )

        response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid or expired authentication credentials."

    auth_harness(scenario)


def test_missing_or_invalid_bearer_token_is_rejected(auth_harness) -> None:
    async def scenario(client: AsyncClient, _session_factory) -> None:
        missing = await client.get("/api/v1/auth/me")
        invalid = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer not-a-jwt"},
        )

        assert missing.status_code == 401
        assert invalid.status_code == 401
        assert missing.headers["www-authenticate"] == "Bearer"

    auth_harness(scenario)
