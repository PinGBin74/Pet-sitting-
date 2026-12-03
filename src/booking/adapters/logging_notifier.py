import structlog

from booking.domain.booking import BookingRequested


class LoggingNotifier:
    """Production implementation of the Notifier port."""

    def __init__(self) -> None:
        self._log = structlog.get_logger(__name__)

    async def booking_requested(self, event: BookingRequested) -> None:
        self._log.info(
            "booking_requested",
            booking_id=str(event.booking_id),
            host_id=str(event.host_id),
            owner_id=str(event.owner_id),
        )
