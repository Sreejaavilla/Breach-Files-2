from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import CheckConstraint, DateTime, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import configure_mappers

from app.db.base import Base
from app.models import (
    AdminCaseGrant,
    AuditEvent,
    Challenge,
    ChallengeAttempt,
    ChallengeAttemptGrant,
    ChallengeAttemptReview,
    ChallengeTimer,
    ChallengeTimerExtension,
    ChallengeVersion,
    Registration,
    RegistrationStageChallenge,
    RegistrationStageProgress,
    ReviewAppeal,
    ReviewAppealDecision,
    StageReport,
    StageReportReview,
    StageReportVersion,
    User,
)


EXPECTED_TABLES = {
    "users",
    "participants",
    "cases",
    "stages",
    "challenges",
    "challenge_versions",
    "admin_case_grants",
    "registrations",
    "registration_control_events",
    "registration_stage_progress",
    "registration_stage_challenges",
    "challenge_release_events",
    "challenge_timers",
    "challenge_timer_extensions",
    "challenge_attempt_grants",
    "challenge_attempts",
    "challenge_attempt_reviews",
    "review_appeals",
    "review_appeal_decisions",
    "stage_reports",
    "stage_report_versions",
    "stage_report_reviews",
    "audit_events",
}


def _constraints(model: type) -> set[str | None]:
    return {constraint.name for constraint in model.__table__.constraints}


def test_all_23_individual_models_register_and_configure() -> None:
    configure_mappers()

    assert set(Base.metadata.tables) == EXPECTED_TABLES
    assert not any(name.startswith("team") for name in Base.metadata.tables)


def test_case_scoped_admin_grants_and_registration_uniqueness() -> None:
    active_grant = next(
        index
        for index in AdminCaseGrant.__table__.indexes
        if index.name == "uq_admin_case_grants_active_user_case_role"
    )
    assert active_grant.unique is True
    assert str(active_grant.dialect_options["postgresql"]["where"]) == "revoked_at IS NULL"
    assert any(
        isinstance(constraint, UniqueConstraint)
        and {column.name for column in constraint.columns} == {"participant_id", "case_id"}
        for constraint in Registration.__table__.constraints
    )


def test_stage_unlock_snapshots_version_and_case_scope() -> None:
    assert "uq_registration_stage_progress" in _constraints(RegistrationStageProgress)
    assert {
        tuple(element.parent.name for element in constraint.elements)
        for constraint in RegistrationStageProgress.__table__.foreign_key_constraints
    } >= {
        ("registration_id", "case_id"),
        ("stage_id", "case_id"),
    }
    assert "manifest_snapshot" in RegistrationStageChallenge.__table__.c
    assert "challenge_version_id" in RegistrationStageChallenge.__table__.c
    assert isinstance(RegistrationStageChallenge.__table__.c.manifest_snapshot.type, JSONB)
    assert (
        "uq_registration_stage_challenges_registration_challenge"
        in _constraints(RegistrationStageChallenge)
    )


def test_challenge_versions_and_attempt_submissions_are_versioned_and_idempotent() -> None:
    assert {"title", "description", "max_score", "manifest"} <= set(
        ChallengeVersion.__table__.c.keys()
    )
    assert "uq_challenge_attempts_idempotency" in _constraints(ChallengeAttempt)
    assert {"challenge_version_id", "request_hash", "idempotency_key"} <= set(
        ChallengeAttempt.__table__.c.keys()
    )
    assert "attempt_grant_id" in ChallengeAttempt.__table__.c
    assert "timer_id" not in ChallengeAttemptGrant.__table__.c
    assert any(
        isinstance(constraint, CheckConstraint)
        and "ADD_DURATION" in str(constraint.sqltext)
        and "SET_DEADLINE" in str(constraint.sqltext)
        for constraint in ChallengeTimerExtension.__table__.constraints
    )
    assert "uq_challenge_timers_registration_challenge" in _constraints(ChallengeTimer)


def test_review_and_appeal_history_are_append_only_in_migration() -> None:
    assert "original_review_id" in ReviewAppeal.__table__.c
    assert "uq_review_appeal_decisions_number" in _constraints(ReviewAppealDecision)
    assert "attempt_id" in ChallengeAttemptReview.__table__.c
    assert "report_version_id" in StageReportReview.__table__.c
    assert "report" in StageReportVersion.__table__.c
    assert "registration_id" in StageReport.__table__.c
    assert "participant_id" in StageReport.__table__.c
    assert "uq_challenge_attempt_reviews_id_registration" in _constraints(
        ChallengeAttemptReview
    )

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "20261129_0001_initial_schema.py"
    )
    migration = migration_path.read_text(encoding="utf-8")
    assert "guard_challenge_version_immutability" in migration
    assert "trg_appeal_decision_case_scope" in migration
    assert "trg_timer_extension_case_admin" in migration
    assert "trg_audit_events_no_truncate" in migration
    assert "CREATE TRIGGER trg_registration_stage_challenges_append_only" in migration
    assert "op.create_table('teams'" not in migration
    assert "INSERT INTO" not in migration


def test_audit_and_timestamps_are_postgresql_safe() -> None:
    assert isinstance(AuditEvent.__table__.c.metadata.type, JSONB)
    assert {"ix_audit_events_actor_time", "ix_audit_events_entity_time"} <= {
        index.name for index in AuditEvent.__table__.indexes
    }
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, DateTime):
                assert column.type.timezone is True
    actor_fk = next(iter(AuditEvent.__table__.c.actor_user_id.foreign_keys))
    assert actor_fk.ondelete == "RESTRICT"
    for table in Base.metadata.tables.values():
        for constraint in table.foreign_key_constraints:
            assert constraint.ondelete == "RESTRICT", table.name
    assert User.__tablename__ == "users"
    assert Challenge.__tablename__ == "challenges"


def test_initial_baseline_matches_orm_table_and_column_metadata() -> None:
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "20261129_0001_initial_schema.py"
    )
    migration = migration_path.read_text(encoding="utf-8")
    migration_tables = {
        table_name: body
        for table_name, body in re.findall(
            r"op\.create_table\('([^']+)',(.*?)(?=^\s{4}\)\s*$)",
            migration,
            flags=re.MULTILINE | re.DOTALL,
        )
    }

    assert set(migration_tables) == EXPECTED_TABLES
    for table_name, table in Base.metadata.tables.items():
        migration_columns = set(
            re.findall(r"sa\.Column\('([^']+)'", migration_tables[table_name])
        )
        expected_columns = set(table.columns.keys())
        if table_name == "cases":
            expected_columns -= {
                "registration_opens_at",
                "registration_closes_at",
                "registration_override_open",
            }
        assert migration_columns == expected_columns, table_name
        for index in table.indexes:
            assert index.name in migration
        for constraint in table.constraints:
            if constraint.name:
                if (
                    table_name == "cases"
                    and constraint.name == "ck_cases_registration_window_order"
                ):
                    continue
                assert constraint.name in migration


def test_case_registration_window_extension_has_a_follow_up_migration() -> None:
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "20261130_0002_case_registration_windows.py"
    )
    migration = migration_path.read_text(encoding="utf-8")

    assert 'revision: str = "20261130_0002"' in migration
    assert 'down_revision: Union[str, None] = "20261129_0001"' in migration
    assert "op.add_column(" in migration
    assert "ck_cases_registration_window_order" in migration
    assert "registration_opens_at <= registration_closes_at" in migration
