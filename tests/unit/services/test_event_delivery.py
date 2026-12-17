from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.ports.processed_events import Claim, ProcessedEvents
from booking.services.event_delivery import AlreadyProcessed, DeadLetter, EventDelivery, Retry


def test_duplicate_for_one_consumer_does_not_skip_the_other() -> None:
    event = Event(uuid4(), EventKind.BOOKING_CONFIRMED, uuid4(), datetime.now(UTC))
    leases = Mock(spec=ProcessedEvents)
    leases.claim.side_effect = [Claim.ACQUIRED, Claim.PROCESSED, Claim.ACQUIRED]
    leases.complete.return_value = True
    delivery = EventDelivery(leases, max_attempts=3, lease_seconds=60, completed_ttl_seconds=86400)
    mail, cache = Mock(), Mock()

    assert delivery.handle("mail", event, 1, mail) is None
    assert delivery.handle("mail", event, 1, mail) == AlreadyProcessed()
    assert delivery.handle("cache", event, 1, cache) is None
    mail.assert_called_once_with(event)
    cache.assert_called_once_with(event)
    assert [call.args[0] for call in leases.complete.call_args_list] == ["mail", "cache"]


def test_busy_lease_defers_without_consuming_an_attempt() -> None:
    event = Event(uuid4(), EventKind.BOOKING_CONFIRMED, uuid4(), datetime.now(UTC))
    leases = Mock(spec=ProcessedEvents)
    leases.claim.return_value = Claim.BUSY
    delivery = EventDelivery(leases, max_attempts=3, lease_seconds=60, completed_ttl_seconds=86400)
    mail = Mock()

    result = delivery.handle("mail", event, 3, mail)
    assert isinstance(result, Retry)
    assert result.attempt == 3 and result.delay_seconds > 0
    mail.assert_not_called()
    leases.release.assert_not_called()


def test_temporary_failure_backs_off_and_a_permanent_failure_does_not_retry() -> None:
    event = Event(uuid4(), EventKind.BOOKING_CONFIRMED, uuid4(), datetime.now(UTC))
    leases = Mock(spec=ProcessedEvents)
    leases.claim.return_value = Claim.ACQUIRED
    delivery = EventDelivery(leases, max_attempts=3, lease_seconds=60, completed_ttl_seconds=86400)
    mail = Mock(side_effect=TemporaryFailure)

    first = delivery.handle("mail", event, 1, mail)
    second = delivery.handle("mail", event, 2, mail)
    assert isinstance(first, Retry) and first.attempt == 2 and 1 <= first.delay_seconds <= 2
    assert isinstance(second, Retry) and second.attempt == 3 and 2 <= second.delay_seconds <= 4
    assert isinstance(delivery.handle("mail", event, 3, mail), DeadLetter)
    mail.side_effect = PermanentFailure
    assert isinstance(delivery.handle("mail", event, 1, mail), DeadLetter)
    assert leases.release.call_count == 4
    leases.complete.assert_not_called()
