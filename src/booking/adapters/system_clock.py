from datetime import UTC, date, datetime, tzinfo


class SystemClock:
    """Real time. Tests use StubClock instead."""

    def __init__(self, timezone: tzinfo = UTC) -> None:
        self._timezone = timezone

    def now(self) -> datetime:
        return datetime.now(self._timezone)

    def today(self) -> date:
        return self.now().date()
