from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "",
    summary="Check API liveness",
    description="Confirms that the API process is running; it does not check database readiness.",
)
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/database",
    summary="Check database readiness",
    description="Runs a lightweight query against PostgreSQL and reports service readiness.",
)
async def database_health_check(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.warning(
            "Database readiness check failed",
            extra={
                "event": "database_health_check_failed",
                "error_type": type(exc).__name__,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "unavailable", "database": "unavailable"},
        ) from exc

    return {"status": "ok", "database": "ok"}
