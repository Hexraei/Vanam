"""Time helpers. All stored times are UTC ISO-8601."""

from datetime import UTC, datetime


def now_utc() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
