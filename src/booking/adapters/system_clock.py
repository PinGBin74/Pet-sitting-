from datetime import UTC, date, datetime


class SystemClock:
    """Real time. Tests use StubClock instead."""

    def now(self) -> datetime:
        return datetime.now(UTC)

    def today(self) -> date:
        return self.now().date()
