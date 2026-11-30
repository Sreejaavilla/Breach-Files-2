from __future__ import annotations

from typing import Annotated
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.models import Participant, User
from app.schemas.auth import (
    AccountCreate,
    AccountResponse,
    LoginRequest,
    ParticipantProfile,
    PublicUser,
    TokenResponse,
)
from app.services.auth import (
    ACCESS_TOKEN_LIFETIME,
    DuplicateEmailError,
    InvalidCredentialsError,
    authenticate_user,
    create_access_token,
    create_participant_account,
    decode_access_token,
    get_active_account,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
bearer_scheme = HTTPBearer(auto_error=False)
unauthorized = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired authentication credentials.",
    headers={"WWW-Authenticate": "Bearer"},
)


def account_response(user: User, participant: Participant) -> AccountResponse:
    return AccountResponse(
        user=PublicUser.model_validate(user),
        participant=ParticipantProfile.model_validate(participant),
    )


@router.post(
    "/register",
    response_model=AccountResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an individual participant account",
)
async def register_account(
    request: AccountCreate,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AccountResponse:
    try:
        user, participant = await create_participant_account(
            session,
            email=str(request.email),
            password=request.password.get_secret_value(),
            display_name=request.display_name,
            institution=request.institution,
        )
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    return account_response(user, participant)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate and issue an access token",
)
async def login(
    request: LoginRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TokenResponse:
    try:
        user = await authenticate_user(
            session,
            email=str(request.email),
            password=request.password.get_secret_value(),
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return TokenResponse(
        access_token=create_access_token(user.id),
        expires_in=int(ACCESS_TOKEN_LIFETIME.total_seconds()),
    )


async def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    try:
        user_id: UUID = decode_access_token(credentials.credentials)
    except jwt.InvalidTokenError as exc:
        raise unauthorized from exc

    user = await session.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise unauthorized
    return user


async def get_current_account(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> tuple[User, Participant]:
    account = await get_active_account(session, user.id)
    if account is None:
        raise unauthorized
    return account


@router.get(
    "/me",
    response_model=AccountResponse,
    summary="Get the authenticated user's account and participant profile",
)
async def get_me(
    account: Annotated[tuple[User, Participant], Depends(get_current_account)],
) -> AccountResponse:
    return account_response(*account)
