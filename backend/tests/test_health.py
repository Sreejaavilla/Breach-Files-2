from __future__ import annotations

from collections.abc import Callable

import pytest
from httpx import Response


def test_health_check_reports_api_liveness(
    client: Callable[[str], Response],
) -> None:
    response = client("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_health_check_reports_ready_database(
    client: Callable[[str], Response],
    successful_database: None,
) -> None:
    response = client("/api/v1/health/database")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_database_health_check_hides_connection_details(
    client: Callable[[str], Response],
    failing_database: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    response = client("/api/v1/health/database")

    assert response.status_code == 503
    assert response.json() == {
        "detail": {"status": "unavailable", "database": "unavailable"}
    }
    assert "test:test@" not in response.text
    assert any(
        getattr(record, "event", None) == "database_health_check_failed"
        and getattr(record, "error_type", None) == "OperationalError"
        for record in caplog.records
    )


def test_database_health_check_handles_socket_connection_refusal(
    client: Callable[[str], Response],
    connection_refused_database: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    response = client("/api/v1/health/database")

    assert response.status_code == 503
    assert response.json() == {
        "detail": {"status": "unavailable", "database": "unavailable"}
    }
    assert any(
        getattr(record, "event", None) == "database_health_check_failed"
        and getattr(record, "error_type", None) == "ConnectionRefusedError"
        for record in caplog.records
    )
