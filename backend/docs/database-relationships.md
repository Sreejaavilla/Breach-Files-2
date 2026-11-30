# Database relationships

The schema models individual participation only. All primary keys are UUIDs.
Foreign keys to retained domain and decision records use `ON DELETE RESTRICT`;
historical rows are corrected through new events or decisions, not deletion.
Timestamps are timezone-aware PostgreSQL `timestamptz`.

## Entity relationship diagram

```mermaid
erDiagram
    USERS {
        uuid id PK
        string email UK
    }
    PARTICIPANTS {
        uuid id PK
        uuid user_id FK
        string investigator_id UK
    }
    CASES {
        uuid id PK
        string case_code UK
        timestamptz registration_opens_at
        timestamptz registration_closes_at
        boolean registration_override_open
    }
    STAGES {
        uuid id PK
        uuid case_id FK
        int stage_number
    }
    CHALLENGES {
        uuid id PK
        uuid stage_id FK
        string challenge_code UK
    }
    CHALLENGE_VERSIONS {
        uuid id PK
        uuid challenge_id FK
        int version_number
        int max_score
    }
    ADMIN_CASE_GRANTS {
        uuid id PK
        uuid user_id FK
        uuid case_id FK
        uuid granted_by_user_id FK
    }
    REGISTRATIONS {
        uuid id PK
        uuid participant_id FK
        uuid case_id FK
    }
    REGISTRATION_CONTROL_EVENTS {
        uuid id PK
        uuid registration_id FK
        uuid actor_user_id FK
    }
    REGISTRATION_STAGE_PROGRESS {
        uuid id PK
        uuid registration_id FK
        uuid stage_id FK
        uuid case_id FK
    }
    REGISTRATION_STAGE_CHALLENGES {
        uuid id PK
        uuid registration_id FK
        uuid stage_id FK
        uuid challenge_id FK
        uuid challenge_version_id FK
    }
    CHALLENGE_RELEASE_EVENTS {
        uuid id PK
        uuid registration_id FK
        uuid challenge_id FK
        uuid challenge_version_id FK
        uuid actor_user_id FK
    }
    CHALLENGE_TIMERS {
        uuid id PK
        uuid registration_id FK
        uuid challenge_id FK
    }
    CHALLENGE_TIMER_EXTENSIONS {
        uuid id PK
        uuid timer_id FK
        uuid authorized_by_user_id FK
    }
    CHALLENGE_ATTEMPT_GRANTS {
        uuid id PK
        uuid registration_id FK
        uuid challenge_id FK
        uuid granted_by_user_id FK
    }
    CHALLENGE_ATTEMPTS {
        uuid id PK
        uuid registration_id FK
        uuid challenge_id FK
        uuid challenge_version_id FK
        uuid attempt_grant_id FK
    }
    CHALLENGE_ATTEMPT_REVIEWS {
        uuid id PK
        uuid attempt_id FK
        uuid registration_id FK
        uuid reviewed_by_user_id FK
    }
    REVIEW_APPEALS {
        uuid id PK
        uuid original_review_id FK
        uuid registration_id FK
    }
    REVIEW_APPEAL_DECISIONS {
        uuid id PK
        uuid appeal_id FK
        uuid decided_by_user_id FK
    }
    STAGE_REPORTS {
        uuid id PK
        uuid registration_id FK
        uuid stage_id FK
        uuid participant_id FK
    }
    STAGE_REPORT_VERSIONS {
        uuid id PK
        uuid stage_report_id FK
        uuid submitted_by_participant_id FK
    }
    STAGE_REPORT_REVIEWS {
        uuid id PK
        uuid stage_report_id FK
        uuid report_version_id FK
        uuid reviewed_by_user_id FK
    }
    AUDIT_EVENTS {
        uuid id PK
        uuid actor_user_id FK
        uuid entity_id
    }

    USERS ||--o| PARTICIPANTS : owns
    CASES ||--o{ STAGES : contains
    STAGES ||--o{ CHALLENGES : contains
    CHALLENGES ||--o{ CHALLENGE_VERSIONS : versioned_as

    USERS ||--o{ ADMIN_CASE_GRANTS : granted_to
    CASES ||--o{ ADMIN_CASE_GRANTS : scopes
    USERS ||--o{ ADMIN_CASE_GRANTS : grants
    PARTICIPANTS ||--o{ REGISTRATIONS : registers
    CASES ||--o{ REGISTRATIONS : receives
    REGISTRATIONS ||--o{ REGISTRATION_CONTROL_EVENTS : controls
    USERS ||--o{ REGISTRATION_CONTROL_EVENTS : acts
    REGISTRATIONS ||--o{ REGISTRATION_STAGE_PROGRESS : progresses
    STAGES ||--o{ REGISTRATION_STAGE_PROGRESS : tracked_for
    REGISTRATION_STAGE_PROGRESS ||--o{ REGISTRATION_STAGE_CHALLENGES : snapshots
    CHALLENGES ||--o{ REGISTRATION_STAGE_CHALLENGES : unlocked
    CHALLENGE_VERSIONS ||--o{ REGISTRATION_STAGE_CHALLENGES : pinned

    REGISTRATION_STAGE_CHALLENGES ||--o{ CHALLENGE_RELEASE_EVENTS : releases
    USERS ||--o{ CHALLENGE_RELEASE_EVENTS : acts
    REGISTRATION_STAGE_CHALLENGES ||--o| CHALLENGE_TIMERS : starts
    CHALLENGE_TIMERS ||--o{ CHALLENGE_TIMER_EXTENSIONS : extended_by
    USERS ||--o{ CHALLENGE_TIMER_EXTENSIONS : authorizes
    REGISTRATION_STAGE_CHALLENGES ||--o{ CHALLENGE_ATTEMPT_GRANTS : grants
    USERS ||--o{ CHALLENGE_ATTEMPT_GRANTS : issues
    REGISTRATION_STAGE_CHALLENGES ||--o{ CHALLENGE_ATTEMPTS : receives
    CHALLENGE_ATTEMPT_GRANTS o|--o{ CHALLENGE_ATTEMPTS : may_authorize
    CHALLENGE_ATTEMPTS ||--o{ CHALLENGE_ATTEMPT_REVIEWS : reviewed_by
    USERS ||--o{ CHALLENGE_ATTEMPT_REVIEWS : reviews
    REGISTRATIONS ||--o{ CHALLENGE_ATTEMPT_REVIEWS : scopes
    CHALLENGE_ATTEMPT_REVIEWS ||--o| REVIEW_APPEALS : appealed
    REGISTRATIONS ||--o{ REVIEW_APPEALS : submits
    REVIEW_APPEALS ||--o{ REVIEW_APPEAL_DECISIONS : decided_by
    USERS ||--o{ REVIEW_APPEAL_DECISIONS : decides

    REGISTRATION_STAGE_PROGRESS ||--o| STAGE_REPORTS : receives
    STAGE_REPORTS ||--o{ STAGE_REPORT_VERSIONS : versioned_as
    PARTICIPANTS ||--o{ STAGE_REPORTS : owns
    STAGE_REPORT_VERSIONS ||--o{ STAGE_REPORT_REVIEWS : reviewed
    USERS ||--o{ STAGE_REPORT_REVIEWS : reviews
    USERS ||--o{ AUDIT_EVENTS : acts
```

`audit_events.entity_id` is deliberately polymorphic and therefore has no
foreign key; `entity_type` identifies the referenced domain type.

## Integrity and service boundaries

- A user has at most one participant profile. Each participant can register
  once per case. There is no team, membership, or team-progress table.
- Registration timestamps are case-scoped. The database enforces opening time
  not later than closing time; services use PostgreSQL time to enforce the
  window. A case administrator's reopen flag overrides the configured window
  without altering its timestamps, and registration-control changes are
  recorded in the append-only audit log.
- Cases contain stages numbered 1-5. A stage belongs to one case, and its
  challenge codes and sort order are constrained. Composite foreign keys in
  registration progress and unlock snapshots guarantee the registration,
  stage, and challenge all belong to the same case/stage.
- `admin_case_grants` contains only case-scoped roles (`case_admin`,
  `content_editor`, `reviewer`). A partial unique index prevents duplicate
  active grants for the same user, case, and role. Database triggers require
  active case-admin grants for registration controls, challenge releases,
  attempt grants, and timer extensions; review decisions require an active
  reviewer or case-admin grant for that case.
- A stage unlock must create its immutable `registration_stage_challenges`
  manifest rows and update stage progress in one transaction. Each row pins a
  challenge version and JSONB snapshot. The application must lock progression
  rows and make stage N available only after stage N-1 for that registration
  is complete.
- The timer's unique `(registration_id, challenge_id)` constraint arbitrates
  concurrent first opens. The application should use one transaction and an
  insert-on-conflict pattern to return the same timer to concurrent requests.
- Timer extensions are append-only. `ADD_DURATION` records an exact positive
  duration; `SET_DEADLINE` records the requested deadline. Both require a
  strictly later deadline, a reason, and a case-admin authorization. No
  expiration predicate prevents extending an already-expired timer.
- Attempt grants are independent records; no timer-extension FK or side
  effect changes attempt allowance. An attempt can optionally reference the
  grant that authorized it.
- Attempts have a registration-scoped unique idempotency key and request
  hash. The service must persist/resolve that key transactionally: an equal
  hash returns the existing attempt; a different request under the same key
  is rejected as a conflict.
- Challenge versions can be edited only before any registration snapshot or
  attempt references them. Reviews and appeal decisions are append-only.
  `review_appeals.original_review_id` is unique, preserving one appeal of an
  original decision; later decisions receive monotonically increasing
  `decision_number` values instead of overwriting history.
- Stage-report submissions are immutable numbered versions, and reviews
  reference a specific version. Challenge and appeal scores cannot exceed the
  maximum score in the pinned challenge version.
- Audit triggers reject row updates/deletes and table truncation. They are
  defense in depth: the runtime database role must be distinct from and must
  not own tables. See [database schema](./database-schema.md#database-roles-and-audit-protection)
  for required role configuration.
