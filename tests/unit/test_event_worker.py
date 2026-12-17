import signal
from collections.abc import Callable
from datetime import UTC, datetime
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest

from booking.adapters.rabbit_event_bus import UnknownKind
from booking.ports.cache import CacheUnavailable
from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.ports.processed_events import Claim, ProcessedEvents
from booking.services.event_delivery import DeadLetter, EventDelivery
from booking.workers.__main__ import UnclassifiedFailure, classified, invalidate_search, main, run


def test_shutdown_finishes_the_current_delivery_without_taking_another() -> None:
    bus = MagicMock()
    broker = bus.connect.return_value.__enter__.return_value
    event = Event(uuid4(), EventKind.BOOKING_CONFIRMED, uuid4(), datetime.now(UTC))
    message = Mock()
    message.decode.return_value = event, 2
    broker.take.return_value = message
    stopping = False

    def stop_after_processing(*args: object) -> None:
        nonlocal stopping
        stopping = True

    delivery = Mock()
    delivery.handle.side_effect = stop_after_processing
    mail, cache = Mock(), Mock()
    run(bus, delivery, {"mail": mail, "cache": cache}, lambda: stopping)
    delivery.handle.assert_called_once()
    consumer, handled, attempt, _ = delivery.handle.call_args.args
    assert (consumer, handled, attempt) == ("mail", event, 2)
    broker.settle.assert_called_once_with("mail", message, None)
    broker.take.assert_called_once_with("mail")


def test_invalid_message_reaches_dead_letters_even_without_a_known_event_id() -> None:
    bus = MagicMock()
    broker = bus.connect.return_value.__enter__.return_value
    message = Mock()
    message.decode.side_effect = PermanentFailure
    broker.take.return_value = message
    delivery = Mock()
    stopping = False

    def settle(*args: object) -> None:
        nonlocal stopping
        stopping = True

    broker.settle.side_effect = settle
    run(bus, delivery, {"mail": Mock()}, lambda: stopping)
    delivery.handle.assert_not_called()
    broker.settle.assert_called_once_with("mail", message, DeadLetter("PermanentFailure"))


def test_search_ignores_declines_but_retries_when_invalidation_is_unavailable() -> None:
    cache = Mock()
    cache.invalidate_hosts.side_effect = CacheUnavailable
    kind = EventKind.BOOKING_DECLINED
    invalidate_search(cache, Event(uuid4(), kind, uuid4(), datetime.now(UTC)))
    cache.invalidate_hosts.assert_not_called()
    with pytest.raises(TemporaryFailure):
        invalidate_search(
            cache, Event(uuid4(), EventKind.BOOKING_CANCELLED, uuid4(), datetime.now(UTC))
        )


def test_worker_registers_signals_and_closes_its_resources(monkeypatch: pytest.MonkeyPatch) -> None:
    handlers = {}
    engine, valkey = Mock(), Mock()
    monkeypatch.setattr(signal, "signal", handlers.__setitem__)
    monkeypatch.setattr("booking.workers.__main__.build_engine", Mock(return_value=engine))
    monkeypatch.setattr("booking.workers.__main__.valkey_client", Mock(return_value=valkey))

    def stop_worker(
        bus: object, delivery: object, consumers: dict, stopping: Callable[[], bool]
    ) -> None:
        assert not stopping()
        assert len(consumers) == 2
        assert handlers[signal.SIGINT] is handlers[signal.SIGTERM]
        handlers[signal.SIGTERM](signal.SIGTERM, None)
        assert stopping()

    monkeypatch.setattr("booking.workers.__main__.run", stop_worker)
    main()
    valkey.close.assert_called_once()
    engine.dispose.assert_called_once()


def _run_once(message: Mock, handler: Callable[[Event], None], delivery: object) -> MagicMock:
    """Run the worker loop for exactly one message and return the broker session."""
    bus = MagicMock()
    broker = bus.connect.return_value.__enter__.return_value
    broker.take.return_value = message
    stopping = False

    def settle(*args: object) -> None:
        nonlocal stopping
        stopping = True

    broker.settle.side_effect = settle
    run(bus, delivery, {"mail": handler}, lambda: stopping)  # type: ignore[arg-type]
    return broker


def test_unclassified_error_goes_to_dead_letters_instead_of_crashing_the_worker() -> None:
    """A poison message must not stop the queue: KeyError is neither temporary nor
    permanent, and escaping the loop would crash, redeliver and crash again."""
    event = Event(uuid4(), EventKind.BOOKING_REQUESTED, uuid4(), datetime.now(UTC))
    message = Mock()
    message.decode.return_value = event, 1
    leases = Mock(spec=ProcessedEvents)
    leases.claim.return_value = Claim.ACQUIRED
    delivery = EventDelivery(leases, max_attempts=3, lease_seconds=60, completed_ttl_seconds=60)

    broker = _run_once(message, Mock(side_effect=KeyError("subject")), delivery)

    broker.settle.assert_called_once_with(
        "mail", message, DeadLetter("UnclassifiedFailure: KeyError")
    )
    leases.release.assert_called_once()  # the lease is not left to block a redelivery
    leases.complete.assert_not_called()


def test_classified_failures_pass_through_unchanged() -> None:
    event = Event(uuid4(), EventKind.BOOKING_REQUESTED, uuid4(), datetime.now(UTC))
    for failure in (TemporaryFailure, PermanentFailure):
        with pytest.raises(failure) as raised:
            classified("mail", Mock(side_effect=failure))(event)
        assert not isinstance(raised.value, UnclassifiedFailure)


def test_unknown_event_kind_is_acknowledged_not_dead_lettered() -> None:
    message = Mock()
    message.decode.side_effect = UnknownKind("BookingWithdrawn", str(uuid4()))
    delivery = Mock()

    broker = _run_once(message, Mock(), delivery)

    delivery.handle.assert_not_called()
    broker.settle.assert_called_once_with("mail", message, None)
