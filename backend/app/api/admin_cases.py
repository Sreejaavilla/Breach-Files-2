from __future__ import annotations

from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.db.session import get_db_session
from app.models import Case, User
from app.schemas.cases import (
    CaseSummary,
    RegistrationOverrideRequest,
    RegistrationResponse,
    RegistrationWindowUpdate,
)
from app.services.cases import (
    CaseAdminForbiddenError,
    CaseNotFoundError,
    RegistrationStateError,
    approve_withdrawn_reregistration,
    close_reopened_registration,
    configure_registration_window,
    registration_status,
    reopen_registration,
)

router = APIRouter(prefix="/admin/cases", tags=["case administration"])


def _raise_admin_error(error: Exception) -> NoReturn:
    if isinstance(error, CaseNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found.",
        ) from error
    if isinstance(error, CaseAdminForbiddenError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An active case administrator grant is required.",
        ) from error
    if isinstance(error, RegistrationStateError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The registration window is not in a state that permits this operation.",
        ) from error
    raise error


async def _admin_case_response(
    session: AsyncSession,
    case: Case,
) -> CaseSummary:
    database_now = await session.scalar(select(func.now()))
    return CaseSummary(
        id=case.id,
        case_code=case.case_code,
        title=case.title,
        description=case.description,
        registration_opens_at=case.registration_opens_at,
        registration_closes_at=case.registration_closes_at,
        registration_status=registration_status(case, database_now),  # type: ignore[arg-type]
    )


@router.put(
    "/{case_id}/registration-window",
    response_model=CaseSummary,
    summary="Configure case registration timestamps",
)
async def update_registration_window(
    case_id: UUID,
    request: RegistrationWindowUpdate,
    actor: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CaseSummary:
    try:
        case = await configure_registration_window(
            session,
            case_id=case_id,
            actor=actor,
            opens_at=request.registration_opens_at,
            closes_at=request.registration_closes_at,
            reason=request.reason,
        )
    except (CaseNotFoundError, CaseAdminForbiddenError) as exc:
        _raise_admin_error(exc)
    return await _admin_case_response(session, case)


@router.post(
    "/{case_id}/reopen-registration",
    response_model=CaseSummary,
    summary="Reopen registration after its configured close",
)
async def reopen_case_registration(
    case_id: UUID,
    request: RegistrationOverrideRequest,
    actor: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CaseSummary:
    try:
        case = await reopen_registration(
            session,
            case_id=case_id,
            actor=actor,
            reason=request.reason,
        )
    except (CaseNotFoundError, CaseAdminForbiddenError, RegistrationStateError) as exc:
        _raise_admin_error(exc)
    return await _admin_case_response(session, case)


@router.post(
    "/{case_id}/close-reopened-registration",
    response_model=CaseSummary,
    summary="Close a reopened registration window",
)
async def close_case_registration(
    case_id: UUID,
    request: RegistrationOverrideRequest,
    actor: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CaseSummary:
    try:
        case = await close_reopened_registration(
            session,
            case_id=case_id,
            actor=actor,
            reason=request.reason,
        )
    except (CaseNotFoundError, CaseAdminForbiddenError, RegistrationStateError) as exc:
        _raise_admin_error(exc)
    return await _admin_case_response(session, case)


@router.post(
    "/{case_id}/registrations/{registration_id}/approve-reregistration",
    response_model=RegistrationResponse,
    summary="Approve an individual participant's re-registration",
)
async def approve_reregistration(
    case_id: UUID,
    registration_id: UUID,
    request: RegistrationOverrideRequest,
    actor: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RegistrationResponse:
    try:
        registration, case = await approve_withdrawn_reregistration(
            session,
            case_id=case_id,
            registration_id=registration_id,
            actor=actor,
            reason=request.reason,
        )
    except (CaseNotFoundError, CaseAdminForbiddenError, RegistrationStateError) as exc:
        _raise_admin_error(exc)
    return RegistrationResponse(
        id=registration.id,
        case_id=case.id,
        case_code=case.case_code,
        case_title=case.title,
        status=registration.status,
        registered_at=registration.registered_at,
    )
