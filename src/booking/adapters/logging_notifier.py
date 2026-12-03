"""Notifications written to the log. A real channel replaces it later (C-06)."""

import structlog

from booking.domain.booking import BookingRequested


class LoggingNotifier:
    """Implements `Notifier`. Writes identifiers and dates only, no contacts."""

    def __init__(self) -> None:
        self._log = structlog.get_logger(__name__)

    async def booking_requested(self, event: BookingRequested) -> None:
        self._log.info(
            "booking_requested_notified",
            booking_id=str(event.booking_id),
            host_id=str(event.host_id),
            check_in=event.period.check_in.isoformat(),
            check_out=event.period.check_out.isoformat(),
        )
