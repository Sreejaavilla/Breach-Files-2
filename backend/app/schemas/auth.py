from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


class AccountCreate(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)
    display_name: Annotated[str, Field(min_length=1, max_length=120)]
    institution: Annotated[str | None, Field(max_length=200)] = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("display_name", mode="before")
    @classmethod
    def normalize_display_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("institution", mode="before")
    @classmethod
    def normalize_institution(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    is_active: bool
    is_verified: bool
    created_at: datetime


class ParticipantProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    investigator_id: str
    display_name: str
    institution: str | None
    created_at: datetime


class AccountResponse(BaseModel):
    user: PublicUser
    participant: ParticipantProfile


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
