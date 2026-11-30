"""PostgreSQL ORM models for the individual Breach Files competition."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("length(email) > 0", name="ck_users_email_nonempty"),
        CheckConstraint("length(password_hash) > 0", name="ck_users_password_hash_nonempty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class Participant(TimestampMixin, Base):
    __tablename__ = "participants"
    __table_args__ = (
        CheckConstraint("length(investigator_id) > 0", name="ck_participants_id_nonempty"),
        CheckConstraint("length(display_name) > 0", name="ck_participants_name_nonempty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    investigator_id: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    institution: Mapped[str | None] = mapped_column(String(200))


class Case(TimestampMixin, Base):
    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("length(case_code) > 0", name="ck_cases_code_nonempty"),
        CheckConstraint("length(title) > 0", name="ck_cases_title_nonempty"),
        CheckConstraint(
            "publication_status IN ('draft', 'published', 'archived')",
            name="ck_cases_publication_status",
        ),
        CheckConstraint(
            "registration_opens_at IS NULL OR registration_closes_at IS NULL "
            "OR registration_opens_at <= registration_closes_at",
            name="ck_cases_registration_window_order",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    publication_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="draft"
    )
    registration_opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    registration_closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    registration_override_open: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )


class Stage(TimestampMixin, Base):
    __tablename__ = "stages"
    __table_args__ = (
        CheckConstraint("stage_number BETWEEN 1 AND 5", name="ck_stages_number_range"),
        CheckConstraint("length(stage_code) > 0", name="ck_stages_code_nonempty"),
        CheckConstraint("length(title) > 0", name="ck_stages_title_nonempty"),
        CheckConstraint(
            "publication_status IN ('draft', 'published', 'archived')",
            name="ck_stages_publication_status",
        ),
        UniqueConstraint("case_id", "stage_number", name="uq_stages_case_number"),
        UniqueConstraint("case_id", "stage_code", name="uq_stages_case_code"),
        UniqueConstraint("id", "case_id", name="uq_stages_id_case"),
        Index("ix_stages_case_publication", "case_id", "publication_status", "stage_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    stage_number: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_code: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    publication_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="draft"
    )


class Challenge(TimestampMixin, Base):
    __tablename__ = "challenges"
    __table_args__ = (
        CheckConstraint("length(challenge_code) > 0", name="ck_challenges_code_nonempty"),
        CheckConstraint("sort_order >= 0", name="ck_challenges_sort_nonnegative"),
        CheckConstraint(
            "publication_status IN ('draft', 'published', 'archived')",
            name="ck_challenges_publication_status",
        ),
        UniqueConstraint("stage_id", "sort_order", name="uq_challenges_stage_sort_order"),
        UniqueConstraint("id", "stage_id", name="uq_challenges_id_stage"),
        Index("ix_challenges_stage_publication_order", "stage_id", "publication_status", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    stage_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stages.id", ondelete="RESTRICT"), nullable=False
    )
    challenge_code: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    publication_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="draft"
    )


class ChallengeVersion(TimestampMixin, Base):
    __tablename__ = "challenge_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="ck_challenge_versions_number_positive"),
        CheckConstraint("length(title) > 0", name="ck_challenge_versions_title_nonempty"),
        CheckConstraint("max_score >= 0", name="ck_challenge_versions_score_nonnegative"),
        CheckConstraint("jsonb_typeof(manifest) = 'object'", name="ck_challenge_versions_manifest_object"),
        UniqueConstraint("challenge_id", "version_number", name="uq_challenge_versions_number"),
        UniqueConstraint("id", "challenge_id", name="uq_challenge_versions_id_challenge"),
        Index("ix_challenge_versions_challenge_created", "challenge_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    challenge_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("challenges.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    max_score: Mapped[int] = mapped_column(Integer, nullable=False)
    manifest: Mapped[dict] = mapped_column(JSONB, nullable=False)
    change_note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )


class AdminCaseGrant(TimestampMixin, Base):
    __tablename__ = "admin_case_grants"
    __table_args__ = (
        CheckConstraint(
            "role IN ('case_admin', 'content_editor', 'reviewer')",
            name="ck_admin_case_grants_role",
        ),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= granted_at",
            name="ck_admin_case_grants_revocation_time",
        ),
        CheckConstraint(
            "(revoked_at IS NULL AND revoked_by_user_id IS NULL) OR "
            "(revoked_at IS NOT NULL AND revoked_by_user_id IS NOT NULL)",
            name="ck_admin_case_grants_revocation_actor",
        ),
        Index(
            "uq_admin_case_grants_active_user_case_role",
            "user_id",
            "case_id",
            "role",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("ix_admin_case_grants_case_role", "case_id", "role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    granted_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT")
    )
    reason: Mapped[str | None] = mapped_column(Text)


class Registration(TimestampMixin, Base):
    __tablename__ = "registrations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'suspended', 'withdrawn', 'completed')",
            name="ck_registrations_status",
        ),
        UniqueConstraint("participant_id", "case_id", name="uq_registrations_participant_case"),
        UniqueConstraint("id", "case_id", name="uq_registrations_id_case"),
        UniqueConstraint("id", "participant_id", name="uq_registrations_id_participant"),
        Index("ix_registrations_case_status", "case_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    participant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("participants.id", ondelete="RESTRICT"), nullable=False
    )
    case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RegistrationControlEvent(Base):
    __tablename__ = "registration_control_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('suspended', 'reinstated', 'withdrawn', 'reactivated')",
            name="ck_registration_control_events_type",
        ),
        CheckConstraint("length(reason) > 0", name="ck_registration_control_events_reason"),
        Index("ix_registration_control_events_registration_time", "registration_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("registrations.id", ondelete="RESTRICT"), nullable=False
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RegistrationStageProgress(TimestampMixin, Base):
    __tablename__ = "registration_stage_progress"
    __table_args__ = (
        CheckConstraint(
            "status IN ('locked', 'available', 'in_progress', 'completed')",
            name="ck_registration_stage_progress_status",
        ),
        CheckConstraint(
            "(status = 'locked' AND started_at IS NULL AND unlocked_at IS NULL AND completed_at IS NULL) "
            "OR (status = 'available' AND started_at IS NULL AND unlocked_at IS NOT NULL AND completed_at IS NULL) "
            "OR (status = 'in_progress' AND started_at IS NOT NULL AND unlocked_at IS NOT NULL AND completed_at IS NULL) "
            "OR (status = 'completed' AND started_at IS NOT NULL AND unlocked_at IS NOT NULL AND completed_at IS NOT NULL)",
            name="ck_registration_stage_progress_timestamps",
        ),
        UniqueConstraint("registration_id", "stage_id", name="uq_registration_stage_progress"),
        ForeignKeyConstraint(
            ["registration_id", "case_id"],
            ["registrations.id", "registrations.case_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["stage_id", "case_id"], ["stages.id", "stages.case_id"], ondelete="RESTRICT"
        ),
        Index("ix_registration_stage_progress_status", "registration_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    stage_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    case_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="locked")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unlocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RegistrationStageChallenge(Base):
    __tablename__ = "registration_stage_challenges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["registration_id", "stage_id"],
            ["registration_stage_progress.registration_id", "registration_stage_progress.stage_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["challenge_id", "stage_id"],
            ["challenges.id", "challenges.stage_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["challenge_version_id", "challenge_id"],
            ["challenge_versions.id", "challenge_versions.challenge_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "jsonb_typeof(manifest_snapshot) = 'object'",
            name="ck_registration_stage_challenges_manifest_object",
        ),
        UniqueConstraint(
            "registration_id", "stage_id", "challenge_id",
            name="uq_registration_stage_challenges_challenge",
        ),
        UniqueConstraint(
            "registration_id", "challenge_id",
            name="uq_registration_stage_challenges_registration_challenge",
        ),
        UniqueConstraint(
            "registration_id", "challenge_id", "challenge_version_id",
            name="uq_registration_stage_challenges_version",
        ),
        Index("ix_registration_stage_challenges_stage", "registration_id", "stage_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    stage_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    challenge_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    challenge_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    manifest_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    unlocked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChallengeReleaseEvent(Base):
    __tablename__ = "challenge_release_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["registration_id", "challenge_id", "challenge_version_id"],
            [
                "registration_stage_challenges.registration_id",
                "registration_stage_challenges.challenge_id",
                "registration_stage_challenges.challenge_version_id",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "event_type IN ('released', 'revoked')",
            name="ck_challenge_release_events_type",
        ),
        CheckConstraint("length(reason) > 0", name="ck_challenge_release_events_reason"),
        Index("ix_challenge_release_events_registration_time", "registration_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    challenge_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    challenge_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChallengeTimer(Base):
    __tablename__ = "challenge_timers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["registration_id", "challenge_id"],
            ["registration_stage_challenges.registration_id", "registration_stage_challenges.challenge_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("deadline_at > opened_at", name="ck_challenge_timers_deadline_after_open"),
        CheckConstraint(
            "closed_at IS NULL OR closed_at >= opened_at",
            name="ck_challenge_timers_closed_after_open",
        ),
        UniqueConstraint("registration_id", "challenge_id", name="uq_challenge_timers_registration_challenge"),
        Index("ix_challenge_timers_deadline", "deadline_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    challenge_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChallengeTimerExtension(Base):
    __tablename__ = "challenge_timer_extensions"
    __table_args__ = (
        CheckConstraint(
            "extension_type IN ('ADD_DURATION', 'SET_DEADLINE')",
            name="ck_challenge_timer_extensions_type",
        ),
        CheckConstraint(
            "(extension_type = 'ADD_DURATION' AND duration_seconds > 0 "
            "AND requested_deadline_at IS NULL AND "
            "new_deadline_at = old_deadline_at + duration_seconds * interval '1 second') OR "
            "(extension_type = 'SET_DEADLINE' AND duration_seconds IS NULL "
            "AND requested_deadline_at IS NOT NULL "
            "AND requested_deadline_at = new_deadline_at "
            "AND new_deadline_at > old_deadline_at)",
            name="ck_challenge_timer_extensions_payload",
        ),
        CheckConstraint(
            "length(btrim(reason)) > 0",
            name="ck_challenge_timer_extensions_reason",
        ),
        CheckConstraint(
            "new_deadline_at > old_deadline_at",
            name="ck_challenge_timer_extensions_increases_deadline",
        ),
        Index("ix_challenge_timer_extensions_timer_time", "timer_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    timer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("challenge_timers.id", ondelete="RESTRICT"), nullable=False
    )
    extension_type: Mapped[str] = mapped_column(String(16), nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    requested_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    old_deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    new_deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    authorized_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChallengeAttemptGrant(Base):
    __tablename__ = "challenge_attempt_grants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["registration_id", "challenge_id"],
            ["registration_stage_challenges.registration_id", "registration_stage_challenges.challenge_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("granted_attempts > 0", name="ck_challenge_attempt_grants_positive"),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= granted_at",
            name="ck_challenge_attempt_grants_revocation_time",
        ),
        CheckConstraint(
            "(revoked_at IS NULL AND revoked_by_user_id IS NULL) OR "
            "(revoked_at IS NOT NULL AND revoked_by_user_id IS NOT NULL)",
            name="ck_challenge_attempt_grants_revocation_actor",
        ),
        CheckConstraint("length(reason) > 0", name="ck_challenge_attempt_grants_reason"),
        UniqueConstraint(
            "id", "registration_id", "challenge_id",
            name="uq_challenge_attempt_grants_scope",
        ),
        Index("ix_challenge_attempt_grants_registration_challenge", "registration_id", "challenge_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    challenge_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    granted_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    granted_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT")
    )


class ChallengeAttempt(Base):
    __tablename__ = "challenge_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["registration_id", "challenge_id", "challenge_version_id"],
            [
                "registration_stage_challenges.registration_id",
                "registration_stage_challenges.challenge_id",
                "registration_stage_challenges.challenge_version_id",
            ],
            ondelete="RESTRICT",
        ),
        CheckConstraint("length(idempotency_key) > 0", name="ck_challenge_attempts_idempotency_nonempty"),
        CheckConstraint("length(request_hash) = 64", name="ck_challenge_attempts_request_hash_length"),
        CheckConstraint("jsonb_typeof(response) = 'object'", name="ck_challenge_attempts_response_object"),
        UniqueConstraint("registration_id", "idempotency_key", name="uq_challenge_attempts_idempotency"),
        UniqueConstraint("id", "registration_id", name="uq_challenge_attempts_id_registration"),
        ForeignKeyConstraint(
            ["attempt_grant_id", "registration_id", "challenge_id"],
            [
                "challenge_attempt_grants.id",
                "challenge_attempt_grants.registration_id",
                "challenge_attempt_grants.challenge_id",
            ],
            ondelete="RESTRICT",
            name="fk_challenge_attempts_grant_scope",
        ),
        Index("ix_challenge_attempts_challenge_submitted", "challenge_id", "submitted_at"),
        Index("ix_challenge_attempts_registration_challenge", "registration_id", "challenge_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    challenge_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    challenge_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    attempt_grant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response: Mapped[dict] = mapped_column(JSONB, nullable=False)
    reasoning: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChallengeAttemptReview(Base):
    __tablename__ = "challenge_attempt_reviews"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('accepted', 'rejected', 'needs_revision')",
            name="ck_challenge_attempt_reviews_decision",
        ),
        CheckConstraint("review_number > 0", name="ck_challenge_attempt_reviews_number_positive"),
        CheckConstraint("score_awarded IS NULL OR score_awarded >= 0", name="ck_challenge_attempt_reviews_score_nonnegative"),
        UniqueConstraint("attempt_id", "review_number", name="uq_challenge_attempt_reviews_number"),
        UniqueConstraint("id", "registration_id", name="uq_challenge_attempt_reviews_id_registration"),
        ForeignKeyConstraint(
            ["attempt_id", "registration_id"],
            ["challenge_attempts.id", "challenge_attempts.registration_id"],
            ondelete="RESTRICT",
        ),
        Index("ix_challenge_attempt_reviews_reviewer_time", "reviewed_by_user_id", "reviewed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    attempt_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    review_number: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    score_awarded: Mapped[int | None] = mapped_column(Integer)
    feedback: Mapped[str | None] = mapped_column(Text)
    reviewed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ReviewAppeal(Base):
    __tablename__ = "review_appeals"
    __table_args__ = (
        CheckConstraint("length(reason) > 0", name="ck_review_appeals_reason"),
        UniqueConstraint("original_review_id", name="uq_review_appeals_original_review"),
        ForeignKeyConstraint(
            ["original_review_id", "registration_id"],
            ["challenge_attempt_reviews.id", "challenge_attempt_reviews.registration_id"],
            ondelete="RESTRICT",
        ),
        Index("ix_review_appeals_registration_created", "registration_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    original_review_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ReviewAppealDecision(Base):
    __tablename__ = "review_appeal_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('upheld', 'overturned', 'modified')",
            name="ck_review_appeal_decisions_decision",
        ),
        CheckConstraint("decision_number > 0", name="ck_review_appeal_decisions_number_positive"),
        CheckConstraint("score_awarded IS NULL OR score_awarded >= 0", name="ck_review_appeal_decisions_score_nonnegative"),
        UniqueConstraint("appeal_id", "decision_number", name="uq_review_appeal_decisions_number"),
        Index("ix_review_appeal_decisions_reviewer_time", "decided_by_user_id", "decided_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    appeal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("review_appeals.id", ondelete="RESTRICT"), nullable=False
    )
    decision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    score_awarded: Mapped[int | None] = mapped_column(Integer)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StageReport(TimestampMixin, Base):
    __tablename__ = "stage_reports"
    __table_args__ = (
        ForeignKeyConstraint(
            ["registration_id", "stage_id"],
            ["registration_stage_progress.registration_id", "registration_stage_progress.stage_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["registration_id", "participant_id"],
            ["registrations.id", "registrations.participant_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("registration_id", "stage_id", name="uq_stage_reports_registration_stage"),
        UniqueConstraint("id", "participant_id", name="uq_stage_reports_id_participant"),
        Index("ix_stage_reports_stage_created", "stage_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    registration_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    stage_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    participant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)


class StageReportVersion(Base):
    __tablename__ = "stage_report_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="ck_stage_report_versions_number_positive"),
        CheckConstraint("jsonb_typeof(report) = 'object'", name="ck_stage_report_versions_report_object"),
        ForeignKeyConstraint(
            ["stage_report_id", "submitted_by_participant_id"],
            ["stage_reports.id", "stage_reports.participant_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("stage_report_id", "version_number", name="uq_stage_report_versions_number"),
        UniqueConstraint("id", "stage_report_id", name="uq_stage_report_versions_id_report"),
        Index("ix_stage_report_versions_report_submitted", "stage_report_id", "submitted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    stage_report_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    report: Mapped[dict] = mapped_column(JSONB, nullable=False)
    submitted_by_participant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StageReportReview(Base):
    __tablename__ = "stage_report_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["report_version_id", "stage_report_id"],
            ["stage_report_versions.id", "stage_report_versions.stage_report_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "decision IN ('accepted', 'rejected', 'needs_revision')",
            name="ck_stage_report_reviews_decision",
        ),
        CheckConstraint("score_awarded IS NULL OR score_awarded >= 0", name="ck_stage_report_reviews_score_nonnegative"),
        Index("ix_stage_report_reviews_reviewer_time", "reviewed_by_user_id", "reviewed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    stage_report_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    report_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    score_awarded: Mapped[int | None] = mapped_column(Integer)
    feedback: Mapped[str | None] = mapped_column(Text)
    reviewed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint("length(action) > 0", name="ck_audit_events_action_nonempty"),
        CheckConstraint("length(entity_type) > 0", name="ck_audit_events_entity_type_nonempty"),
        CheckConstraint("jsonb_typeof(metadata) = 'object'", name="ck_audit_events_metadata_object"),
        Index("ix_audit_events_actor_time", "actor_user_id", "created_at"),
        Index("ix_audit_events_entity_time", "entity_type", "entity_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
