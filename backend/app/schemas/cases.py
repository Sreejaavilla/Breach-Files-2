from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RegistrationWindowStatus = Literal["not_yet_open", "open", "closed", "reopened_by_admin"]


class CaseSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_code: str
    title: str
    description: str
    registration_opens_at: datetime | None
    registration_closes_at: datetime | None
    registration_status: RegistrationWindowStatus


class RegistrationWindowUpdate(BaseModel):
    registration_opens_at: datetime | None
    registration_closes_at: datetime | None
    reason: Annotated[str, Field(min_length=1, max_length=2000)]

    @field_validator("registration_opens_at", "registration_closes_at")
    @classmethod
    def require_timezone_aware_timestamp(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("registration timestamps must include a timezone")
        return value

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason must be non-empty")
        return value

    @model_validator(mode="after")
    def validate_registration_window(self) -> RegistrationWindowUpdate:
        if (
            self.registration_opens_at is not None
            and self.registration_closes_at is not None
            and self.registration_opens_at > self.registration_closes_at
        ):
            raise ValueError("registration opening time must not be after closing time")
        return self


class RegistrationOverrideRequest(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=2000)]

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason must be non-empty")
        return value


class RegistrationResponse(BaseModel):
    id: UUID
    case_id: UUID
    case_code: str
    case_title: str
    status: str
    registered_at: datetime


class MyRegistrationItem(RegistrationResponse):
    registration_status: RegistrationWindowStatus
