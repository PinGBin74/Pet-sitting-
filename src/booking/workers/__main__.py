"""Run the mail and cache consumers with python -m booking.workers."""

import signal
from collections.abc import Callable
from time import sleep
from types import FrameType

import structlog

from booking.adapters.rabbit_event_bus import CACHE_QUEUE, MAIL_QUEUE, RabbitEventBus, UnknownKind
from booking.adapters.smtp_notifications import SmtpNotifications
from booking.adapters.valkey_events import ValkeyCache, ValkeyProcessedEvents, valkey_client
from booking.config import ConfigurationError, get_settings
from booking.logging import configure_logging
from booking.ports.cache import Cache, CacheUnavailable
from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.services.event_delivery import (
    AlreadyProcessed,
    DeadLetter,
    EventDelivery,
    Outcome,
    Retry,
)
from booking.storage import build_engine

_LOG = structlog.get_logger(__name__)
_AFFECTS_SEARCH = {
    EventKind.BOOKING_CONFIRMED,
    EventKind.BOOKING_CANCELLED,
    EventKind.HOST_APPROVED,
}


class UnclassifiedFailure(PermanentFailure):
    """A handler raised neither TemporaryFailure nor PermanentFailure.

    Nothing says a retry would help, and an exception escaping the loop would
    crash the worker, return the message to its queue and crash it again: one
    poison message would stop the whole queue. It goes to dead letters instead.
    """


def classified(consumer: str, handler: Callable[[Event], None]) -> Callable[[Event], None]:
    def handle(event: Event) -> None:
        try:
            handler(event)
        except (TemporaryFailure, PermanentFailure):
            raise
        except Exception as error:
            # The trace is logged here: in dead letters only the type name remains.
            _LOG.exception(
                "event_handler_crashed",
                consumer=consumer,
                event_id=str(event.id),
                event_kind=event.kind.value,
            )
            raise UnclassifiedFailure(type(error).__name__) from error

    return handle


def _log_outcome(consumer: str, event: Event, attempt: int, outcome: Outcome) -> None:
    fields = {"consumer": consumer, "event_id": str(event.id), "event_kind": event.kind.value}
    if outcome is None:
        _LOG.info("event_processed", **fields, attempt=attempt)
    elif isinstance(outcome, AlreadyProcessed):
        _LOG.info("event_already_processed", **fields)
    elif isinstance(outcome, Retry):
        _LOG.warning(
            "event_retry_scheduled",
            **fields,
            attempt=outcome.attempt,
            delay_s=outcome.delay_seconds,
        )
    else:
        _LOG.warning("event_dead_lettered", **fields, attempt=attempt, reason=outcome.reason)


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
                        outcome: Outcome
                        try:
                            event, attempt = message.decode()
                        except UnknownKind as unknown:
                            _LOG.info(
                                "event_ignored",
                                consumer=queue,
                                event_id=unknown.event_id,
                                event_kind=unknown.kind,
                            )
                            broker.settle(queue, message, None)
                            continue
                        except PermanentFailure as error:
                            outcome = DeadLetter(type(error).__name__)
                            broker.settle(queue, message, outcome)
                            _LOG.warning(
                                "event_dead_lettered", consumer=queue, reason=outcome.reason
                            )
                            continue
                        _LOG.info(
                            "event_received",
                            consumer=queue,
                            event_id=str(event.id),
                            event_kind=event.kind.value,
                            attempt=attempt,
                        )
                        outcome = delivery.handle(queue, event, attempt, classified(queue, handler))
                        broker.settle(queue, message, outcome)
                        _log_outcome(queue, event, attempt, outcome)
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
