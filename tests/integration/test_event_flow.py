"""Event flow: published event reaches the consumer queue"""

from datetime import UTC, datetime
from uuid import uuid4

from booking.adapters.rabbit_event_bus import CACHE_QUEUE, RabbitEventBus
from booking.ports.event_bus import Event, EventKind


def test_published_event_reaches_cache_queue(broker_url: str) -> None:
    bus = RabbitEventBus(broker_url)
    event = Event(
        id=uuid4(),
        kind=EventKind.BOOKING_CONFIRMED,
        subject_id=uuid4(),
        occurred_at=datetime.now(UTC),
    )

    bus.publish(event)

    with bus.connect() as session:
        delivery = session.take(CACHE_QUEUE)
        assert delivery is not None
        decoded, _ = delivery.decode()
        assert decoded.id == event.id
        session.settle(CACHE_QUEUE, delivery, None)
