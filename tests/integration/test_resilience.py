"""Retries, dead letters, deduplication and crashes against a real RabbitMQ and Valkey.

Every test gets an exchange and queues of its own, so a parallel run does not
take another test's messages. Waiting is by condition with a deadline, never
a fixed pause (docs/testing/flaky.md).
"""

import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pika
import pytest
from redis import Redis

from booking.adapters import rabbit_event_bus
from booking.adapters.rabbit_event_bus import Delivery, RabbitEventBus, RabbitSession
from booking.adapters.valkey_events import ValkeyProcessedEvents, valkey_client
from booking.ports.event_bus import Event, EventKind, TemporaryFailure
from booking.services.event_delivery import AlreadyProcessed, DeadLetter, EventDelivery, Retry


def wait_for[T](probe: Callable[[], T | None], timeout: float = 10.0) -> T:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = probe()
        if found is not None:
            return found
        time.sleep(0.05)
    raise AssertionError(f"condition not met within {timeout} s")


def event_of(kind: EventKind = EventKind.BOOKING_CONFIRMED) -> Event:
    return Event(uuid4(), kind, uuid4(), datetime.now(UTC))


@pytest.fixture
def queues(broker_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str]]:
    """The production bindings, under names of this test only."""
    suffix = uuid4().hex[:8]
    mail, cache = f"test.{suffix}.mail", f"test.{suffix}.cache"
    exchange = f"test.{suffix}.topic"
    bindings = {
        mail: rabbit_event_bus.BINDINGS[rabbit_event_bus.MAIL_QUEUE],
        cache: rabbit_event_bus.BINDINGS[rabbit_event_bus.CACHE_QUEUE],
    }
    monkeypatch.setattr(rabbit_event_bus, "EXCHANGE", exchange)
    monkeypatch.setattr(rabbit_event_bus, "BINDINGS", bindings)
    yield mail, cache
    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = connection.channel()
    for queue in (mail, cache):
        for name in (queue, f"{queue}.dead", *(f"{queue}.retry.{s}" for s in range(1, 40))):
            channel.queue_delete(name)
    channel.exchange_delete(exchange)
    connection.close()


@pytest.fixture
def valkey(cache_url: str) -> Iterator[Redis]:
    client = valkey_client(cache_url)
    yield client
    client.close()


def take_event(session: RabbitSession, queue: str, event: Event) -> Delivery:
    delivery = wait_for(lambda: session.take(queue))
    decoded, _ = delivery.decode()
    assert decoded.id == event.id
    return delivery


def test_routing_delivers_each_kind_only_to_the_consumers_bound_to_it(
    broker_url: str, queues: tuple[str, str]
) -> None:
    mail, cache = queues
    declined = event_of(EventKind.BOOKING_DECLINED)  # changes no search result
    bus = RabbitEventBus(broker_url)
    bus.publish(declined)

    with bus.connect() as session:
        session.settle(mail, take_event(session, mail, declined), None)
        assert session.take(cache) is None


def test_failed_processing_is_retried_not_deduplicated(valkey: Redis) -> None:
    """The lease is released on failure: the retry is processed, not dropped as a
    duplicate. Without the release the second delivery would find the event
    "taken" and wait out the lease; with the mark set before handling it would be
    dropped for good."""
    event = event_of()
    consumer = f"mail-{uuid4().hex[:8]}"
    delivery = EventDelivery(
        ValkeyProcessedEvents(valkey), max_attempts=3, lease_seconds=60, completed_ttl_seconds=60
    )
    calls: list[Event] = []

    def flaky_mail(handled: Event) -> None:
        calls.append(handled)
        if len(calls) == 1:
            raise TemporaryFailure("mail server unavailable")

    first = delivery.handle(consumer, event, 1, flaky_mail)
    second = delivery.handle(consumer, event, 2, flaky_mail)
    third = delivery.handle(consumer, event, 2, flaky_mail)  # the broker delivered it twice

    assert isinstance(first, Retry)
    assert second is None
    assert third == AlreadyProcessed()
    assert calls == [event, event]


def test_crash_mid_processing_does_not_lose_the_event(
    broker_url: str, queues: tuple[str, str], valkey: Redis
) -> None:
    """The worker dies after taking the message and the lease: no ack, no mark.

    The broker returns the unacknowledged message when the connection drops, and
    the lease expires on its own, so the event is processed after the crash.
    """
    mail, _ = queues
    event = event_of()
    consumer = f"mail-{uuid4().hex[:8]}"
    leases = ValkeyProcessedEvents(valkey)
    bus = RabbitEventBus(broker_url)
    bus.publish(event)

    with bus.connect() as session:  # the process that is about to die
        take_event(session, mail, event)
        leases.claim(consumer, event.id, "dead-worker", lease_seconds=1)
        # leaving the block without settle: the connection closes, nothing is acked

    delivery = EventDelivery(leases, max_attempts=3, lease_seconds=60, completed_ttl_seconds=60)
    handled: list[Event] = []
    with bus.connect() as session:  # the restarted worker
        redelivered = take_event(session, mail, event)
        assert isinstance(delivery.handle(consumer, event, 1, handled.append), Retry)  # leased
        session.settle(mail, redelivered, Retry(1, 1))

        again = take_event(session, mail, event)  # back from the retry queue after 1 s
        outcome = wait_for(
            lambda: "done" if delivery.handle(consumer, event, 1, handled.append) is None else None
        )
        session.settle(mail, again, None)

    assert outcome == "done"
    assert handled == [event]


def test_retry_waits_in_the_consumers_own_queue_then_returns_with_the_next_attempt(
    broker_url: str, queues: tuple[str, str]
) -> None:
    mail, cache = queues
    event = event_of()
    bus = RabbitEventBus(broker_url)
    bus.publish(event)

    with bus.connect() as session:
        session.settle(mail, take_event(session, mail, event), Retry(2, 1))
        assert session.take(mail) is None  # waiting out the delay, not redelivered at once
        returned = take_event(session, mail, event)
        assert returned.decode()[1] == 2
        session.settle(mail, returned, None)
        # The retry went to the mail consumer only, not back through the exchange.
        session.settle(cache, take_event(session, cache, event), None)
        assert session.take(cache) is None


def test_dead_letter_keeps_attempt_reason_and_time(
    broker_url: str, queues: tuple[str, str]
) -> None:
    mail, _ = queues
    event = event_of()
    bus = RabbitEventBus(broker_url)
    bus.publish(event)

    with bus.connect() as session:
        session.settle(mail, take_event(session, mail, event), DeadLetter("MailRejected"))
        dead = take_event(session, f"{mail}.dead", event)
        session.settle(f"{mail}.dead", dead, None)

    assert dead.headers["failure"] == "MailRejected"
    assert dead.headers["attempt"] == 1
    assert datetime.fromisoformat(str(dead.headers["failed_at"])) <= datetime.now(UTC)
