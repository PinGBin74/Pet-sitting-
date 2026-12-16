"""Run the mail and cache consumers with python -m booking.workers."""

import signal
from collections.abc import Callable
from time import sleep
from types import FrameType

import structlog

from booking.adapters.rabbit_event_bus import CACHE_QUEUE, MAIL_QUEUE, RabbitEventBus
from booking.adapters.smtp_notifications import SmtpNotifications
from booking.adapters.valkey_events import ValkeyCache, ValkeyProcessedEvents, valkey_client
from booking.config import ConfigurationError, get_settings
from booking.logging import configure_logging
from booking.ports.cache import Cache, CacheUnavailable
from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.services.event_delivery import DeadLetter, EventDelivery, Retry
from booking.storage import build_engine

_LOG = structlog.get_logger(__name__)
_AFFECTS_SEARCH = {
    EventKind.BOOKING_CONFIRMED,
    EventKind.BOOKING_CANCELLED,
    EventKind.HOST_APPROVED,
}


def invalidate_search(cache: Cache, event: Event) -> None:
    if event.kind in _AFFECTS_SEARCH:
        try:
            cache.invalidate_hosts()
        except CacheUnavailable as error:
            raise TemporaryFailure from error


def run(
    bus: RabbitEventBus,
    delivery: EventDelivery,
    consumers: dict[str, Callable[[Event], None]],
    stopping: Callable[[], bool],
) -> None:
    while not stopping():
        try:
            with bus.connect() as broker:
                while not stopping():
                    idle = True
                    for queue, handler in consumers.items():
                        if stopping():
                            break
                        message = broker.take(queue)
                        if message is None:
                            continue
                        idle = False
                        outcome: Retry | DeadLetter | None
                        try:
                            event, attempt = message.decode()
                        except PermanentFailure as error:
                            outcome = DeadLetter(type(error).__name__)
                        else:
                            outcome = delivery.handle(queue, event, attempt, handler)
                        broker.settle(queue, message, outcome)
                        if isinstance(outcome, DeadLetter):
                            _LOG.warning(
                                "event_dead_lettered", consumer=queue, reason=outcome.reason
                            )
                    if idle and not stopping():
                        broker.idle(0.25)
        except TemporaryFailure as error:
            _LOG.warning("event_worker_unavailable", error=type(error.__cause__).__name__)
            if not stopping():
                sleep(1)


def main() -> None:
    try:
        settings = get_settings()
    except ConfigurationError as error:
        raise SystemExit(str(error)) from None
    configure_logging(settings.log_level)

    stopped = False

    def stop(signum: int, frame: FrameType | None) -> None:
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    engine = build_engine(str(settings.database_url))
    client = valkey_client(str(settings.cache_url))
    cache = ValkeyCache(client)
    try:
        run(
            RabbitEventBus(str(settings.broker_url)),
            EventDelivery(
                ValkeyProcessedEvents(client),
                settings.notification_max_attempts,
                settings.processing_lease_seconds,
                settings.processed_events_ttl_hours * 3600,
            ),
            {
                MAIL_QUEUE: SmtpNotifications(engine, settings.smtp_host, settings.smtp_port),
                CACHE_QUEUE: lambda event: invalidate_search(cache, event),
            },
            lambda: stopped,
        )
    finally:
        client.close()
        engine.dispose()


if __name__ == "__main__":
    main()
