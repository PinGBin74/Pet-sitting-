import signal
from collections.abc import Callable
from datetime import UTC, datetime
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest

from booking.ports.cache import CacheUnavailable
from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.services.event_delivery import DeadLetter
from booking.workers.__main__ import invalidate_search, main, run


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
    delivery.handle.assert_called_once_with("mail", event, 2, mail)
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
