from __future__ import annotations

import os
import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://test:test@localhost:5432/test_database",
)

os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test-only-signing-key-not-for-production-1234567890",
)

from app.db.session import get_db_session  # noqa: E402
from app.main import app  # noqa: E402


class SuccessfulSession:
    async def execute(self, statement: Any) -> None:
        return None


class FailingSession:
    async def execute(self, statement: Any) -> None:
        from sqlalchemy.exc import OperationalError

        raise OperationalError("SELECT 1", {}, OSError("database unavailable"))


class ConnectionRefusedSession:
    async def execute(self, statement: Any) -> None:
        raise ConnectionRefusedError("database unavailable")


@pytest.fixture
def client() -> Callable[[str], Response]:
    def get(path: str) -> Response:
        async def make_request() -> Response:
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://testserver",
            ) as test_client:
                return await test_client.get(path)

        return asyncio.run(make_request())

    return get


@pytest.fixture
def successful_database() -> AsyncIterator[None]:
    async def override_session() -> AsyncIterator[SuccessfulSession]:
        yield SuccessfulSession()

    app.dependency_overrides[get_db_session] = override_session
    yield
    app.dependency_overrides.pop(get_db_session, None)


@pytest.fixture
def failing_database() -> AsyncIterator[None]:
    async def override_session() -> AsyncIterator[FailingSession]:
        yield FailingSession()

    app.dependency_overrides[get_db_session] = override_session
    yield
    app.dependency_overrides.pop(get_db_session, None)


@pytest.fixture
def connection_refused_database() -> AsyncIterator[None]:
    async def override_session() -> AsyncIterator[ConnectionRefusedSession]:
        yield ConnectionRefusedSession()

    app.dependency_overrides[get_db_session] = override_session
    yield
    app.dependency_overrides.pop(get_db_session, None)
