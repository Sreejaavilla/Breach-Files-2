from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AdminCaseGrant,
    AuditEvent,
    Case,
    Participant,
    Registration,
    RegistrationControlEvent,
    User,
)


class CaseNotFoundError(Exception):
    """Raised when a case is not visible or does not exist."""


class RegistrationClosedError(Exception):
    """Raised when participant registration is outside its allowed window."""


class RegistrationExistsError(Exception):
    """Raised when a participant already has a registration for the case."""


class WithdrawnRegistrationError(Exception):
    """Raised when a withdrawn registration needs case-admin approval."""


class RegistrationStateError(Exception):
    """Raised when an admin operation conflicts with the current state."""


class CaseAdminForbiddenError(Exception):
    """Raised when the user has no active case-admin grant."""


def registration_status(case: Case, database_now: datetime) -> str:
    if case.registration_override_open:
        return "reopened_by_admin"
    if (
        case.registration_opens_at is not None
        and database_now < case.registration_opens_at
    ):
        return "not_yet_open"
    if (
        case.registration_closes_at is not None
        and database_now >= case.registration_closes_at
    ):
        return "closed"
    return "open"


async def list_published_cases(session: AsyncSession) -> list[tuple[Case, str]]:
    # Evaluate after acquiring the case lock; now() is fixed at transaction start.
    database_now = await session.scalar(select(func.clock_timestamp()))
    cases = (
        await session.scalars(
            select(Case)
            .where(Case.publication_status == "published")
            .order_by(Case.created_at.desc(), Case.id)
        )
    ).all()
    return [(case, registration_status(case, database_now)) for case in cases]


async def get_published_case(
    session: AsyncSession,
    case_id: UUID,
) -> tuple[Case, str]:
    result = await session.execute(
        select(Case, func.clock_timestamp()).where(
            Case.id == case_id,
            Case.publication_status == "published",
        )
    )
    row = result.one_or_none()
    if row is None:
        raise CaseNotFoundError
    case, database_now = row
    return case, registration_status(case, database_now)


async def register_participant(
    session: AsyncSession,
    *,
    case_id: UUID,
    participant: Participant,
) -> tuple[Registration, Case]:
    try:
        async with session.begin_nested():
            case = await session.scalar(
                select(Case)
                .where(
                    Case.id == case_id,
                    Case.publication_status == "published",
                )
                .with_for_update()
            )
            if case is None:
                raise CaseNotFoundError

            existing = await session.scalar(
                select(Registration)
                .where(
                    Registration.case_id == case.id,
                    Registration.participant_id == participant.id,
                )
                .with_for_update()
            )
            if existing is not None:
                if existing.status == "withdrawn":
                    raise WithdrawnRegistrationError
                raise RegistrationExistsError

            database_now = await session.scalar(select(func.clock_timestamp()))
            if registration_status(case, database_now) in {
                "not_yet_open",
                "closed",
            }:
                raise RegistrationClosedError

            registration = Registration(
                case_id=case.id,
                participant_id=participant.id,
                status="active",
            )
            session.add(registration)
            await session.flush()
        await session.commit()
    except IntegrityError:
        existing = await session.scalar(
            select(Registration).where(
                Registration.case_id == case_id,
                Registration.participant_id == participant.id,
            )
        )
        if existing is not None:
            if existing.status == "withdrawn":
                raise WithdrawnRegistrationError
            raise RegistrationExistsError
        raise
    return registration, case


async def list_participant_registrations(
    session: AsyncSession,
    participant: Participant,
) -> list[tuple[Registration, Case, str]]:
    database_now = await session.scalar(select(func.clock_timestamp()))
    rows = (
        await session.execute(
            select(Registration, Case)
            .join(Case, Case.id == Registration.case_id)
            .where(Registration.participant_id == participant.id)
            .order_by(Registration.registered_at.desc(), Registration.id)
        )
    ).all()
    return [
        (registration, case, registration_status(case, database_now))
        for registration, case in rows
    ]


async def _locked_case_for_admin(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
) -> Case:
    case = await session.scalar(
        select(Case).where(Case.id == case_id).with_for_update()
    )
    if case is None:
        raise CaseNotFoundError
    grant_exists = await session.scalar(
        select(AdminCaseGrant.id).where(
            AdminCaseGrant.user_id == actor.id,
            AdminCaseGrant.case_id == case_id,
            AdminCaseGrant.role == "case_admin",
            AdminCaseGrant.revoked_at.is_(None),
        )
    )
    if grant_exists is None:
        raise CaseAdminForbiddenError
    return case


def _record_admin_audit(
    session: AsyncSession,
    *,
    actor: User,
    case: Case,
    action: str,
    reason: str,
    metadata: dict,
) -> None:
    session.add(
        AuditEvent(
            actor_user_id=actor.id,
            action=action,
            entity_type="case",
            entity_id=case.id,
            reason=reason,
            metadata_json=metadata,
        )
    )


async def configure_registration_window(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
    opens_at: datetime | None,
    closes_at: datetime | None,
    reason: str,
) -> Case:
    async with session.begin_nested():
        case = await _locked_case_for_admin(session, case_id=case_id, actor=actor)
        previous = {
            "registration_opens_at": (
                case.registration_opens_at.isoformat()
                if case.registration_opens_at is not None
                else None
            ),
            "registration_closes_at": (
                case.registration_closes_at.isoformat()
                if case.registration_closes_at is not None
                else None
            ),
        }
        case.registration_opens_at = opens_at
        case.registration_closes_at = closes_at
        case.updated_at = await session.scalar(select(func.clock_timestamp()))
        _record_admin_audit(
            session,
            actor=actor,
            case=case,
            action="case_registration_window_configured",
            reason=reason,
            metadata={
                "previous": previous,
                "registration_opens_at": opens_at.isoformat() if opens_at else None,
                "registration_closes_at": closes_at.isoformat() if closes_at else None,
            },
        )
        await session.flush()
    await session.commit()
    return case


async def reopen_registration(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
    reason: str,
) -> Case:
    async with session.begin_nested():
        case = await _locked_case_for_admin(session, case_id=case_id, actor=actor)
        if case.publication_status != "published":
            raise CaseNotFoundError
        database_now = await session.scalar(select(func.clock_timestamp()))
        if case.registration_override_open or registration_status(case, database_now) != "closed":
            raise RegistrationStateError
        case.registration_override_open = True
        case.updated_at = database_now
        _record_admin_audit(
            session,
            actor=actor,
            case=case,
            action="case_registration_reopened",
            reason=reason,
            metadata={
                "registration_closes_at": (
                    case.registration_closes_at.isoformat()
                    if case.registration_closes_at is not None
                    else None
                ),
            },
        )
        await session.flush()
    await session.commit()
    return case


async def close_reopened_registration(
    session: AsyncSession,
    *,
    case_id: UUID,
    actor: User,
    reason: str,
) -> Case:
    async with session.begin_nested():
        case = await _locked_case_for_admin(session, case_id=case_id, actor=actor)
        if not case.registration_override_open:
            raise RegistrationStateError
        case.registration_override_open = False
        case.updated_at = await session.scalar(select(func.clock_timestamp()))
        _record_admin_audit(
            session,
            actor=actor,
            case=case,
            action="case_registration_reopen_closed",
            reason=reason,
            metadata={
                "registration_closes_at": (
                    case.registration_closes_at.isoformat()
                    if case.registration_closes_at is not None
                    else None
                ),
            },
        )
        await session.flush()
    await session.commit()
    return case


async def approve_withdrawn_reregistration(
    session: AsyncSession,
    *,
    case_id: UUID,
    registration_id: UUID,
    actor: User,
    reason: str,
) -> tuple[Registration, Case]:
    async with session.begin_nested():
        case = await _locked_case_for_admin(session, case_id=case_id, actor=actor)
        registration = await session.scalar(
            select(Registration)
            .where(
                Registration.id == registration_id,
                Registration.case_id == case_id,
            )
            .with_for_update()
        )
        if registration is None:
            raise CaseNotFoundError
        if registration.status != "withdrawn":
            raise RegistrationStateError

        database_now = await session.scalar(select(func.clock_timestamp()))
        registration.status = "active"
        registration.updated_at = database_now
        session.add(
            RegistrationControlEvent(
                registration_id=registration.id,
                actor_user_id=actor.id,
                event_type="reactivated",
                reason=reason,
                metadata_json={"approved_reregistration": True},
            )
        )
        _record_admin_audit(
            session,
            actor=actor,
            case=case,
            action="case_registration_reregistration_approved",
            reason=reason,
            metadata={"registration_id": str(registration.id)},
        )
        await session.flush()
    await session.commit()
    return registration, case
