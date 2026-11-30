# Database schema

The PostgreSQL 16 schema is defined by the SQLAlchemy models in
`backend/app/models/entities.py` and the Alembic chain beginning with
`backend/alembic/versions/20261129_0001_initial_schema.py`. The initial baseline
creates the 23 tables below; subsequent revisions extend those tables without
replacing the baseline. The schema contains no case, participant, challenge, or
competition seed data. There are no team tables or team ownership paths.

| Area | Tables | Key guarantees |
|---|---|---|
| Identity and case content | `users`, `participants`, `cases`, `stages`, `challenges`, `challenge_versions` | UUID keys, unique identities/codes, stages numbered 1-5, challenge content versioned with a version-specific title, description, score ceiling, and JSONB manifest |
| Case authorization | `admin_case_grants` | Every grant targets one case and one user; roles are constrained; a partial unique index allows only one unrevoked grant per user, case, and role |
| Individual registration | `registrations`, `registration_control_events`, `registration_stage_progress`, `registration_stage_challenges` | One registration per participant/case; stage progression and unlock snapshots are registration-scoped; composite foreign keys prevent cross-case/stage/challenge associations |
| Release and timing | `challenge_release_events`, `challenge_timers`, `challenge_timer_extensions` | One timer per registration/challenge; extensions are append-only and use `ADD_DURATION` or `SET_DEADLINE`; every extension carries a reason and an active case-admin check |
| Attempts and review | `challenge_attempt_grants`, `challenge_attempts`, `challenge_attempt_reviews`, `review_appeals`, `review_appeal_decisions` | Attempt grants are independent of timers; registration-scoped idempotency keys; version-specific scoring; immutable original reviews and append-only appeal decisions |
| Stage reports | `stage_reports`, `stage_report_versions`, `stage_report_reviews` | One report per registration/stage with immutable submitted versions and append-only, case-scoped review history |
| Audit | `audit_events` | JSONB metadata and actor reference; triggers reject updates, deletes, and truncation |

All identifiers are UUIDs. Timestamps use timezone-aware PostgreSQL
`timestamptz` columns, with server-side `now()` defaults where appropriate.
Foreign keys to historical or operational records use `ON DELETE RESTRICT`.
Database checks constrain state values, positive version/review numbers,
non-empty required strings, JSONB object shapes, deadlines, scores, and
timestamp/state consistency.

## Content versioning and unlock snapshots

`challenge_versions` stores the complete version-specific challenge title,
description, maximum score, and JSONB manifest. When a participant unlocks a
stage, the service must insert one `registration_stage_challenges` row for each
challenge in that stage, pinning its `challenge_version_id` and copying the
published version data into `manifest_snapshot` in the same transaction as the
progress transition. Snapshot rows and submitted challenge versions are frozen
by database triggers once created/used. The initial migration does not create
challenge content.

Challenge-attempt reviews and appeal decisions compare awarded scores with the
maximum score in the attempt's pinned challenge version, not a mutable current
challenge definition.

## Concurrency and idempotency contracts

The database provides unique constraints as the final concurrency guard:

- The first-open timer is unique on `(registration_id, challenge_id)`. The
  service must insert with `ON CONFLICT`/equivalent and return the winning
  timer, rather than relying on a check-then-insert sequence.
- A submission idempotency key is unique on `(registration_id,
  idempotency_key)`. Submission handling must persist a request hash and use
  insert-on-conflict within the submission transaction; a retry with the same
  key and same hash returns the existing attempt, while a different hash is a
  conflict.
- Timer-extension rows and attempt-grant rows are separate. Increasing a
  deadline never creates, consumes, or changes an attempt grant.

These are schema safeguards; the Phase 1 baseline does not implement service
endpoints or transaction orchestration.

## Registration windows

Revision `20261130_0002` adds nullable timezone-aware
`cases.registration_opens_at` and `cases.registration_closes_at` columns, plus
the non-null, default-false `cases.registration_override_open` flag. A check
constraint rejects a configured opening time later than the closing time.
Published-case discovery reports the window state using PostgreSQL server time.
An active case administrator can reopen a closed window without changing its
configured deadline; each configure, reopen, and close action requires a reason
and is recorded in the existing append-only audit log.

## Database roles and audit protection

Run Alembic using `MIGRATION_DATABASE_URL`, a dedicated schema-owner login that
is different from the runtime `DATABASE_URL` login. The Alembic environment
refuses to proceed if the migration URL is absent or uses the same login.
Provision runtime permissions separately: the application role must not own
tables; it should receive only the required application DML, and `audit_events`
should be insert/select only. The audit triggers are defense in depth and do
not replace role separation because a table owner can disable triggers.

The existing Compose file is intentionally unchanged. Its API connection
currently uses the PostgreSQL bootstrap user, so deployment operators must
provision a separate restricted runtime login and configure it before treating
that Compose setup as production-ready. Migrations are not run by the API
container.

## References

See [database relationships](./database-relationships.md) for foreign-key
relationships, append-only guarantees, and transaction boundaries.
