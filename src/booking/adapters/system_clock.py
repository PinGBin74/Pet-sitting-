"""The real clock. Tests use a fixed one (tests/doubles.py)."""

from datetime import UTC, date, datetime, tzinfo


class SystemClock:
    """Implements `Clock`. `today` is taken in the service's time zone."""

    def __init__(self, timezone: tzinfo = UTC) -> None:
        self._timezone = timezone

    def now(self) -> datetime:
        return datetime.now(UTC)

    def today(self) -> date:
        return datetime.now(self._timezone).date()
