from __future__ import annotations

import asyncio
from logging.config import fileConfig
from pathlib import Path
import sys
from urllib.parse import urlsplit

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.db.base import Base
from app import models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
if settings.migration_database_url is None:
    raise RuntimeError(
        "MIGRATION_DATABASE_URL must identify a schema-owner login distinct from DATABASE_URL"
    )

database_url = settings.migration_database_url.get_secret_value()
runtime_url = urlsplit(settings.database_url.get_secret_value())
migration_url = urlsplit(database_url)
if (
    runtime_url.hostname != migration_url.hostname
    or runtime_url.port != migration_url.port
    or runtime_url.path != migration_url.path
):
    raise RuntimeError("MIGRATION_DATABASE_URL must target the same database as DATABASE_URL")
if runtime_url.username == migration_url.username:
    raise RuntimeError("MIGRATION_DATABASE_URL must use a different database login than DATABASE_URL")
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=database_url.replace("%", "%%"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        {"sqlalchemy.url": database_url},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
