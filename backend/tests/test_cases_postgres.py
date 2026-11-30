from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import TypeVar

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.auth import get_current_user
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db_session
from app.main import app
from app.models import (
    AdminCaseGrant,
    AuditEvent,
    Case,
    Participant,
    Registration,
    RegistrationControlEvent,
    User,
)
from app.services.auth import create_access_token

T = TypeVar("T")


@pytest.fixture
def postgres_harness() -> Callable[[Callable[..., Awaitable[T]]], T]:
    database_url = os.environ.get("POSTGRES_TEST_URL")
    if not database_url:
        pytest.skip("Set POSTGRES_TEST_URL to a disposable PostgreSQL 16 test database.")

    def run_scenario(scenario: Callable[..., Awaitable[T]]) -> T:
        async def run() -> T:
            engine = create_async_engine(database_url, pool_pre_ping=True)
            try:
                async with engine.connect() as connection:
                    outer_transaction = await connection.begin()
                    session_factory = async_sessionmaker(
                        bind=connection,
                        class_=AsyncSession,
                        expire_on_commit=False,
                        join_transaction_mode="create_savepoint",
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
                        if outer_transaction.is_active:
                            await outer_transaction.rollback()
            finally:
                await engine.dispose()

        return asyncio.run(run())

    return run_scenario


async def make_case(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    publication_status: str = "published",
    registration_opens_at=None,
    registration_closes_at=None,
    registration_override_open: bool = False,
) -> Case:
    async with session_factory() as session:
        case = Case(
            case_code=f"TEST-{uuid.uuid4().hex[:12]}",
            title="PostgreSQL test case",
            description="Case used only in a rolled-back integration test.",
            publication_status=publication_status,
            registration_opens_at=registration_opens_at,
            registration_closes_at=registration_closes_at,
            registration_override_open=registration_override_open,
        )
        session.add(case)
        await session.flush()
        await session.commit()
        return case


async def make_participant(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    admin_case_id: uuid.UUID | None = None,
) -> tuple[User, Participant]:
    async with session_factory() as session:
        suffix = uuid.uuid4().hex
        user = User(
            email=f"{suffix}@example.test",
            password_hash="not-used-by-this-integration-test",
            is_active=True,
            is_verified=False,
        )
        session.add(user)
        await session.flush()
        participant = Participant(
            user_id=user.id,
            investigator_id=f"BF-TEST-{suffix}",
            display_name="PostgreSQL Test Participant",
        )
        session.add(participant)
        if admin_case_id is not None:
            session.add(
                AdminCaseGrant(
                    user_id=user.id,
                    case_id=admin_case_id,
                    role="case_admin",
                    granted_by_user_id=user.id,
                )
            )
        await session.flush()
        await session.commit()
        return user, participant


async def bearer_request(
    client: AsyncClient,
    method: str,
    url: str,
    user: User,
    *,
    json: dict | None = None,
):
    return await client.request(
        method,
        url,
        headers={"Authorization": f"Bearer {create_access_token(user.id)}"},
        json=json,
    )


def test_published_case_discovery_hides_draft_and_archived(postgres_harness) -> None:
    async def scenario(client, session_factory) -> None:
        published = await make_case(session_factory, publication_status="published")
        draft = await make_case(session_factory, publication_status="draft")
        archived = await make_case(session_factory, publication_status="archived")

        listed = await client.get("/api/v1/cases")
        assert listed.status_code == 200
        found_ids = {row["id"] for row in listed.json()}
        assert str(published.id) in found_ids
        assert str(draft.id) not in found_ids
        assert str(archived.id) not in found_ids

        assert (await client.get(f"/api/v1/cases/{published.id}")).status_code == 200
        assert (await client.get(f"/api/v1/cases/{draft.id}")).status_code == 404
        assert (await client.get(f"/api/v1/cases/{archived.id}")).status_code == 404

    postgres_harness(scenario)


def test_registration_is_blocked_before_opening(postgres_harness) -> None:
    async def scenario(client, session_factory) -> None:
        async with session_factory() as session:
            database_now = await session.scalar(select(func.now()))
        case = await make_case(
            session_factory,
            registration_opens_at=database_now + timedelta(hours=1),
            registration_closes_at=database_now + timedelta(hours=2),
        )
        user, _ = await make_participant(session_factory)

        discovered = await client.get(f"/api/v1/cases/{case.id}")
        rejected = await bearer_request(
            client,
            "POST",
            f"/api/v1/cases/{case.id}/register",
            user,
        )

        assert discovered.json()["registration_status"] == "not_yet_open"
        assert rejected.status_code == 403

    postgres_harness(scenario)


def test_registration_succeeds_during_open_window(postgres_harness) -> None:
    async def scenario(client, session_factory) -> None:
        async with session_factory() as session:
            database_now = await session.scalar(select(func.now()))
        case = await make_case(
            session_factory,
            registration_opens_at=database_now - timedelta(hours=1),
            registration_closes_at=database_now + timedelta(hours=1),
        )
        user, participant = await make_participant(session_factory)

        response = await bearer_request(
            client,
            "POST",
            f"/api/v1/cases/{case.id}/register",
            user,
        )

        assert response.status_code == 201
        assert response.json()["case_id"] == str(case.id)
        assert response.json()["status"] == "active"
        assert response.json()["registered_at"]
        registrations = await client.get(
            "/api/v1/cases/registrations/me",
            headers={"Authorization": f"Bearer {create_access_token(user.id)}"},
        )
        assert registrations.status_code == 200
        assert len(registrations.json()) == 1
        assert registrations.json()[0]["case_code"] == case.case_code

    postgres_harness(scenario)


def test_registration_is_blocked_after_deadline(postgres_harness) -> None:
    async def scenario(client, session_factory) -> None:
        async with session_factory() as session:
            database_now = await session.scalar(select(func.now()))
        case = await make_case(
            session_factory,
            registration_closes_at=database_now - timedelta(seconds=1),
        )
        user, _ = await make_participant(session_factory)

        response = await bearer_request(
            client,
            "POST",
            f"/api/v1/cases/{case.id}/register",
            user,
        )

        assert response.status_code == 403
        assert (await client.get(f"/api/v1/cases/{case.id}")).json()[
            "registration_status"
        ] == "closed"

    postgres_harness(scenario)


def test_case_admin_reopens_and_closes_registration(postgres_harness) -> None:
    async def scenario(client, session_factory) -> None:
        async with session_factory() as session:
            database_now = await session.scalar(select(func.now()))
        close_time = database_now - timedelta(minutes=5)
        case = await make_case(
            session_factory,
            registration_opens_at=database_now - timedelta(days=1),
            registration_closes_at=close_time,
        )
        admin, _ = await make_participant(session_factory, admin_case_id=case.id)
        participant, _ = await make_participant(session_factory)

        reopened = await bearer_request(
            client,
            "POST",
            f"/api/v1/admin/cases/{case.id}/reopen-registration",
            admin,
            json={"reason": "Approved late registration period"},
        )
        assert reopened.status_code == 200
        assert reopened.json()["registration_status"] == "reopened_by_admin"
        assert datetime.fromisoformat(
            reopened.json()["registration_closes_at"].replace("Z", "+00:00")
        ).astimezone(timezone.utc) == close_time.astimezone(timezone.utc)

        registered = await bearer_request(
            client,
            "POST",
            f"/api/v1/cases/{case.id}/register",
            participant,
        )
        assert registered.status_code == 201

        closed = await bearer_request(
            client,
            "POST",
            f"/api/v1/admin/cases/{case.id}/close-reopened-registration",
            admin,
            json={"reason": "Approved period has ended"},
        )
        assert closed.status_code == 200
        assert closed.json()["registration_status"] == "closed"
        assert datetime.fromisoformat(
            closed.json()["registration_closes_at"].replace("Z", "+00:00")
        ).astimezone(timezone.utc) == close_time.astimezone(timezone.utc)

        second_participant, _ = await make_participant(session_factory)
        rejected = await bearer_request(
            client,
            "POST",
            f"/api/v1/cases/{case.id}/register",
            second_participant,
        )
        assert rejected.status_code == 403

        async with session_factory() as session:
            audit_rows = (
                await session.scalars(
                    select(AuditEvent).where(
                        AuditEvent.entity_id == case.id,
                        AuditEvent.action.in_(
                            [
                                "case_registration_reopened",
                                "case_registration_reopen_closed",
                            ]
                        ),
                    )
                )
            ).all()
        assert len(audit_rows) == 2
        assert all(row.reason for row in audit_rows)

    postgres_harness(scenario)


def test_case_admin_configures_window_and_audit_reason(postgres_harness) -> None:
    async def scenario(client, session_factory) -> None:
        async with session_factory() as session:
            database_now = await session.scalar(select(func.now()))
        case = await make_case(session_factory)
        admin, _ = await make_participant(session_factory, admin_case_id=case.id)
        opens_at = database_now + timedelta(hours=1)
        closes_at = database_now + timedelta(hours=2)

        response = await bearer_request(
            client,
            "PUT",
            f"/api/v1/admin/cases/{case.id}/registration-window",
            admin,
            json={
                "registration_opens_at": opens_at.isoformat(),
                "registration_closes_at": closes_at.isoformat(),
                "reason": "Set the case enrollment window",
            },
        )

        assert response.status_code == 200
        assert response.json()["registration_status"] == "not_yet_open"
        async with session_factory() as session:
            audit = await session.scalar(
                select(AuditEvent).where(
                    AuditEvent.entity_id == case.id,
                    AuditEvent.action == "case_registration_window_configured",
                )
            )
        assert audit is not None
        assert audit.reason == "Set the case enrollment window"

    postgres_harness(scenario)


def test_duplicate_registration_and_admin_approval_for_withdrawn(
    postgres_harness,
) -> None:
    async def scenario(client, session_factory) -> None:
        case = await make_case(session_factory)
        participant_user, participant = await make_participant(session_factory)
        admin, _ = await make_participant(session_factory, admin_case_id=case.id)
        async with session_factory() as session:
            withdrawn = Registration(
                participant_id=participant.id,
                case_id=case.id,
                status="withdrawn",
            )
            session.add(withdrawn)
            await session.flush()
            await session.commit()
            withdrawn_id = withdrawn.id

        denied = await bearer_request(
            client,
            "POST",
            f"/api/v1/cases/{case.id}/register",
            participant_user,
        )
        assert denied.status_code == 409
        assert "administrator" in denied.json()["detail"]

        approved = await bearer_request(
            client,
            "POST",
            f"/api/v1/admin/cases/{case.id}/registrations/{withdrawn_id}/approve-reregistration",
            admin,
            json={"reason": "Participant provided withdrawal appeal"},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "active"

        duplicate = await bearer_request(
            client,
            "POST",
            f"/api/v1/cases/{case.id}/register",
            participant_user,
        )
        assert duplicate.status_code == 409
        async with session_factory() as session:
            event = await session.scalar(
                select(RegistrationControlEvent).where(
                    RegistrationControlEvent.registration_id == withdrawn_id,
                    RegistrationControlEvent.event_type == "reactivated",
                )
            )
        assert event is not None
        assert event.reason == "Participant provided withdrawal appeal"

    postgres_harness(scenario)


def test_unauthorized_case_admin_operations_are_forbidden(postgres_harness) -> None:
    async def scenario(client, session_factory) -> None:
        case = await make_case(session_factory)
        user, _ = await make_participant(session_factory)
        body = {"reason": "This user is not an administrator"}

        configure = await bearer_request(
            client,
            "PUT",
            f"/api/v1/admin/cases/{case.id}/registration-window",
            user,
            json={
                "registration_opens_at": None,
                "registration_closes_at": None,
                **body,
            },
        )
        reopen = await bearer_request(
            client,
            "POST",
            f"/api/v1/admin/cases/{case.id}/reopen-registration",
            user,
            json=body,
        )
        close = await bearer_request(
            client,
            "POST",
            f"/api/v1/admin/cases/{case.id}/close-reopened-registration",
            user,
            json=body,
        )
        assert [configure.status_code, reopen.status_code, close.status_code] == [
            403,
            403,
            403,
        ]

    postgres_harness(scenario)


def test_concurrent_duplicate_registrations_are_serialized() -> None:
    database_url = os.environ.get("POSTGRES_TEST_URL")
    if not database_url:
        pytest.skip("Set POSTGRES_TEST_URL to a disposable PostgreSQL 16 test database.")

    async def scenario() -> None:
        engine = create_async_engine(database_url, pool_pre_ping=True)
        session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        case: Case | None = None
        user: User | None = None

        async def override_session():
            async with session_factory() as session:
                yield session

        try:
            case = await make_case(session_factory)
            user, _ = await make_participant(session_factory)
            app.dependency_overrides[get_db_session] = override_session
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                responses = await asyncio.gather(
                    bearer_request(
                        client,
                        "POST",
                        f"/api/v1/cases/{case.id}/register",
                        user,
                    ),
                    bearer_request(
                        client,
                        "POST",
                        f"/api/v1/cases/{case.id}/register",
                        user,
                    ),
                )
            assert sorted(response.status_code for response in responses) == [201, 409]
            async with session_factory() as session:
                count = await session.scalar(
                    select(func.count(Registration.id)).where(
                        Registration.case_id == case.id
                    )
                )
            assert count == 1
        finally:
            app.dependency_overrides.pop(get_db_session, None)
            async with session_factory() as session:
                if case is not None:
                    await session.execute(
                        delete(Registration).where(Registration.case_id == case.id)
                    )
                if user is not None:
                    await session.execute(
                        delete(Participant).where(Participant.user_id == user.id)
                    )
                    await session.execute(delete(User).where(User.id == user.id))
                if case is not None:
                    await session.execute(delete(Case).where(Case.id == case.id))
                await session.commit()
            await engine.dispose()

    asyncio.run(scenario())


def test_invalid_date_configuration_is_rejected_by_api_and_database(
    postgres_harness,
) -> None:
    async def scenario(client, session_factory) -> None:
        case = await make_case(session_factory)
        admin, _ = await make_participant(session_factory, admin_case_id=case.id)
        async with session_factory() as session:
            database_now = await session.scalar(select(func.now()))
        opens_at = database_now + timedelta(hours=2)
        closes_at = database_now + timedelta(hours=1)
        response = await bearer_request(
            client,
            "PUT",
            f"/api/v1/admin/cases/{case.id}/registration-window",
            admin,
            json={
                "registration_opens_at": opens_at.isoformat(),
                "registration_closes_at": closes_at.isoformat(),
                "reason": "Intentionally invalid test window",
            },
        )
        assert response.status_code == 422

        async with session_factory() as session:
            with pytest.raises(IntegrityError):
                async with session.begin_nested():
                    invalid_case = Case(
                        case_code=f"INVALID-{uuid.uuid4().hex[:12]}",
                        title="Invalid window test",
                        publication_status="draft",
                        registration_opens_at=opens_at,
                        registration_closes_at=closes_at,
                    )
                    session.add(invalid_case)
                    await session.flush()

    postgres_harness(scenario)
