from __future__ import annotations

from urllib.parse import urlsplit


def validate_cors_origins(origins: list[str], *, environment: str) -> list[str]:
    """Validate explicit browser origins and reject wildcard CORS configuration."""
    validated: list[str] = []
    for configured_origin in origins:
        origin = configured_origin.strip().rstrip("/")
        if origin == "*":
            raise ValueError("CORS_ORIGINS must contain explicit origins, not '*'")

        try:
            parsed = urlsplit(origin)
            parsed.port
        except ValueError as exc:
            raise ValueError(f"Invalid CORS origin: {origin!r}") from exc

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or not parsed.hostname
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise ValueError(f"Invalid CORS origin: {origin!r}")

        if environment == "production":
            if parsed.scheme != "https":
                raise ValueError("Production CORS origins must use HTTPS")
            if parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
                raise ValueError("Production CORS origins must not use a localhost host")

        validated.append(origin)

    return validated
