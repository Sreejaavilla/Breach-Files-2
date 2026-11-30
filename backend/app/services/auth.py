from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import uuid

import jwt
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Participant, User

ACCESS_TOKEN_LIFETIME = timedelta(minutes=30)
ACCESS_TOKEN_ALGORITHM = "HS256"
_password_hash = PasswordHash.recommended()


class DuplicateEmailError(Exception):
    """Raised when an account already exists for a normalized email address."""


class InvalidCredentialsError(Exception):
    """Raised for invalid credentials or inactive accounts."""


async def create_participant_account(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    display_name: str,
    institution: str | None,
) -> tuple[User, Participant]:
    normalized_email = email.strip().lower()
    user = User(
        email=normalized_email,
        password_hash=await asyncio.to_thread(_password_hash.hash, password),
        is_verified=False,
    )
    try:
        async with session.begin():
            session.add(user)
            await session.flush()
            participant = Participant(
                user_id=user.id,
                investigator_id=f"BF-{uuid.uuid4().hex.upper()}",
                display_name=display_name.strip(),
                institution=institution.strip() if institution and institution.strip() else None,
            )
            session.add(participant)
            await session.flush()
    except IntegrityError as exc:
        existing_user_id = await session.scalar(
            select(User.id).where(User.email == normalized_email)
        )
        if existing_user_id is not None:
            raise DuplicateEmailError from exc
        raise

    return user, participant


async def authenticate_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
) -> User:
    normalized_email = email.strip().lower()
    user = await session.scalar(select(User).where(User.email == normalized_email))
    if user is None or not await asyncio.to_thread(
        _password_hash.verify,
        password,
        user.password_hash,
    ):
        raise InvalidCredentialsError
    if not user.is_active:
        raise InvalidCredentialsError
    return user


def create_access_token(user_id: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + ACCESS_TOKEN_LIFETIME,
            "type": "access",
        },
        get_settings().jwt_secret_key.get_secret_value(),
        algorithm=ACCESS_TOKEN_ALGORITHM,
    )


def decode_access_token(token: str) -> uuid.UUID:
    claims = jwt.decode(
        token,
        get_settings().jwt_secret_key.get_secret_value(),
        algorithms=[ACCESS_TOKEN_ALGORITHM],
        options={"require": ["exp", "iat", "sub", "type"]},
    )
    if claims.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    try:
        return uuid.UUID(claims["sub"])
    except (TypeError, ValueError, AttributeError) as exc:
        raise jwt.InvalidTokenError("Invalid token subject") from exc


async def get_active_account(
    session: AsyncSession,
    user_id: uuid.UUID,
) -> tuple[User, Participant] | None:
    result = await session.execute(
        select(User, Participant)
        .join(Participant, Participant.user_id == User.id)
        .where(User.id == user_id, User.is_active.is_(True))
    )
    row = result.one_or_none()
    return (row[0], row[1]) if row is not None else None
