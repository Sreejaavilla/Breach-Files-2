# Backend setup

This directory contains the FastAPI service, asynchronous PostgreSQL access,
Alembic migration configuration, and individual participant authentication.
Published-case discovery, individual case registration, and case-admin
registration-window controls are implemented. Scoring policy and stage-unlock
service operations are not implemented.

## Requirements

- Python 3.12 or newer
- Docker Compose v2 for the containerized workflow

## Install dependencies

From the repository root, create and activate a virtual environment, then install
the backend dependencies:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

On systems where `py -3.12` is unavailable, use the path to a Python 3.12+
interpreter in place of `py -3.12`.

## Start PostgreSQL

From the repository root, copy `.env.example` to `.env` and replace the local
development password with a private value. The sample values are only for local
development; do not reuse them in production.

```powershell
Copy-Item .env.example .env
docker compose up -d db
docker compose ps
```

PostgreSQL is considered ready when its `pg_isready` health check passes. The
database port is bound to `127.0.0.1` by default.

## Start FastAPI

For a host-based development run, start PostgreSQL and use the root `.env`, whose
database URL points to `localhost`:

```powershell
python -m uvicorn app.main:app --app-dir backend --reload
```

Alternatively, start the API container (Compose waits for PostgreSQL readiness):

```powershell
docker compose up --build -d
docker compose ps
```

Configure `JWT_SECRET_KEY` in the root `.env` before starting the API. Generate
a private key with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Keep the key out of source control and use a separate secret in each environment.
Authentication endpoints are `POST /api/v1/auth/register`,
`POST /api/v1/auth/login`, and `GET /api/v1/auth/me`. Registration creates only
the user and participant profile. Published cases are available at
`GET /api/v1/cases` and `GET /api/v1/cases/{case_id}`. Authenticated participants
can register at `POST /api/v1/cases/{case_id}/register` and list their
registrations at `GET /api/v1/cases/registrations/me`.

Case administrators can configure registration timestamps at
`PUT /api/v1/admin/cases/{case_id}/registration-window`, reopen a closed window
at `POST /api/v1/admin/cases/{case_id}/reopen-registration`, close an override
at `POST /api/v1/admin/cases/{case_id}/close-reopened-registration`, and approve
a withdrawn participant's re-registration with
`POST /api/v1/admin/cases/{case_id}/registrations/{registration_id}/approve-reregistration`.
These control changes require a reason and are audited. Registration deadlines
are evaluated using PostgreSQL server time.

The API container and host process do not automatically apply migrations.
Before applying any migration, verify the target database is fresh or inspect
its Alembic revision and existing tables. Never point the baseline at a database
whose state has not been verified.

The application connects with `DATABASE_URL`. Alembic requires a separate
`MIGRATION_DATABASE_URL` using a schema-owner login for the same database; the
migration environment rejects a missing URL or a URL that uses the runtime
login. Configure it only in the shell or secret manager used for migrations.
For example:

```powershell
$env:MIGRATION_DATABASE_URL = "postgresql+asyncpg://schema_owner:<secret>@localhost:5433/breach_files"
python -m alembic -c backend\alembic.ini upgrade head
Remove-Item Env:MIGRATION_DATABASE_URL
```

For later model changes, set the same migration-only environment variable,
create a revision, inspect its operations, then apply:

```powershell
python -m alembic -c backend\alembic.ini revision --autogenerate -m "describe schema change"
python -m alembic -c backend\alembic.ini upgrade head
Remove-Item Env:MIGRATION_DATABASE_URL
```

To reverse the initial schema in a disposable development database, run
`python -m alembic -c backend\alembic.ini downgrade base`.
Run migrations from a separate one-off migration process; do not pass
`MIGRATION_DATABASE_URL` into the API container.

The schema design and progression constraints are documented in
[`docs/database-schema.md`](./docs/database-schema.md) and
[`docs/database-relationships.md`](./docs/database-relationships.md).
The current Compose API connection uses the PostgreSQL bootstrap account; keep
that development-only setup out of production and configure a distinct,
restricted runtime role before deployment.

## Tests

From the repository root:

```powershell
python -m pytest backend\tests
```

Run the health endpoint tests alone with:

```powershell
python -m pytest backend\tests\test_health.py
```

The health tests replace the database dependency and do not require a running
PostgreSQL instance.

## Verify the API

- Liveness: `http://localhost:8000/api/v1/health`
- Database readiness: `http://localhost:8000/api/v1/health/database`
- Interactive OpenAPI docs: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

The readiness endpoint returns HTTP 503 when PostgreSQL cannot be queried and
does not return connection details.

## Configuration

Settings are loaded from environment variables, or `.env` in the current
working directory. `JWT_SECRET_KEY` must contain at least 32 UTF-8 bytes.
`DATABASE_URL` must use the
`postgresql+asyncpg://` scheme. `CORS_ORIGINS` is a comma-separated list of
explicit origins; wildcard origins are rejected. Set production origins to the
exact HTTPS frontend origins. Keep `.env` private and configure production
secrets in the deployment platform's secret manager.

Database schema changes belong in Alembic migrations. The `database/schema/`
directory is reserved for schema reference material; it is not a second source
of schema truth.
