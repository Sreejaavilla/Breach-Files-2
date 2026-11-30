from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_account
from app.db.session import get_db_session
from app.models import Case, Participant, Registration, User
from app.schemas.cases import (
    CaseSummary,
    MyRegistrationItem,
    RegistrationResponse,
)
from app.services.cases import (
    CaseNotFoundError,
    RegistrationClosedError,
    RegistrationExistsError,
    WithdrawnRegistrationError,
    get_published_case,
    list_participant_registrations,
    list_published_cases,
    register_participant,
)

router = APIRouter(prefix="/cases", tags=["cases"])


def _case_summary(case: Case, registration_status: str) -> CaseSummary:
    return CaseSummary(
        id=case.id,
        case_code=case.case_code,
        title=case.title,
        description=case.description,
        registration_opens_at=case.registration_opens_at,
        registration_closes_at=case.registration_closes_at,
        registration_status=registration_status,  # type: ignore[arg-type]
    )


def _registration_response(
    registration: Registration,
    case: Case,
) -> RegistrationResponse:
    return RegistrationResponse(
        id=registration.id,
        case_id=case.id,
        case_code=case.case_code,
        case_title=case.title,
        status=registration.status,
        registered_at=registration.registered_at,
    )


@router.get("", response_model=list[CaseSummary], summary="List published cases")
async def list_cases(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[CaseSummary]:
    return [
        _case_summary(case, window_status)
        for case, window_status in await list_published_cases(session)
    ]


@router.get(
    "/{case_id}",
    response_model=CaseSummary,
    summary="Get published case details",
)
async def get_case(
    case_id: UUID,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CaseSummary:
    try:
        case, window_status = await get_published_case(session, case_id)
    except CaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found.",
        ) from exc
    return _case_summary(case, window_status)


@router.post(
    "/{case_id}/register",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register the authenticated participant for a case",
)
async def register_for_case(
    case_id: UUID,
    account: Annotated[
        tuple[User, Participant],
        Depends(get_current_account),
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RegistrationResponse:
    _, participant = account
    try:
        registration, case = await register_participant(
            session,
            case_id=case_id,
            participant=participant,
        )
    except CaseNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found.",
        ) from exc
    except RegistrationClosedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is not open.",
        ) from exc
    except RegistrationExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You are already registered for this case.",
        ) from exc
    except WithdrawnRegistrationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A case administrator must approve re-registration.",
        ) from exc
    return _registration_response(registration, case)


@router.get(
    "/registrations/me",
    response_model=list[MyRegistrationItem],
    summary="List the authenticated participant's registrations",
)
async def list_my_registrations(
    account: Annotated[
        tuple[User, Participant],
        Depends(get_current_account),
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[MyRegistrationItem]:
    _, participant = account
    rows = await list_participant_registrations(session, participant)
    return [
        MyRegistrationItem(
            **_registration_response(registration, case).model_dump(),
            registration_status=window_status,  # type: ignore[arg-type]
        )
        for registration, case, window_status in rows
    ]
