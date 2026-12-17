"""Topic exchange, confirmed publishing, consumer-specific retry and dead-letter queues."""

import json
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import pika
from pika.adapters.blocking_connection import BlockingChannel
from pika.exceptions import AMQPError

from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.services.event_delivery import DeadLetter, Outcome, Retry

# Topic, not fanout: each consumer's queue receives only the kinds it binds to.
# Named apart from the former fanout exchange "booking.events": RabbitMQ refuses
# to redeclare an existing exchange with another type, and developers' broker
# volumes still hold the old one.
EXCHANGE = "booking.topic"
MAIL_QUEUE = "booking.events.mail"
CACHE_QUEUE = "booking.events.cache"
QUEUES = (MAIL_QUEUE, CACHE_QUEUE)

ROUTING_KEYS = {
    EventKind.BOOKING_REQUESTED: "booking.requested",
    EventKind.BOOKING_CONFIRMED: "booking.confirmed",
    EventKind.BOOKING_DECLINED: "booking.declined",
    EventKind.BOOKING_CANCELLED: "booking.cancelled",
    EventKind.HOST_APPROVED: "host.approved",
    EventKind.HOST_REJECTED: "host.rejected",
}
BINDINGS = {
    # Mail goes out for every change of a booking or of a host check.
    MAIL_QUEUE: ("booking.*", "host.*"),
    # Search counts confirmed bookings of approved hosts: only these change it.
    CACHE_QUEUE: ("booking.confirmed", "booking.cancelled", "host.approved"),
}


class InvalidMessage(PermanentFailure):
    pass


class UnknownKind(Exception):
    """A well-formed event of a kind this version does not know: skipped, not failed.

    A newer publisher may add kinds before every consumer learns them; sending
    those to dead letters would fill the queue with messages nobody needs.
    """

    def __init__(self, kind: str, event_id: str) -> None:
        super().__init__(kind)
        self.kind = kind
        self.event_id = event_id


@dataclass(frozen=True, slots=True)
class Delivery:
    tag: int
    body: bytes
    headers: dict[str, object]

    def decode(self) -> tuple[Event, int]:
        try:
            body = json.loads(self.body)
            if body["kind"] not in EventKind:
                raise UnknownKind(str(body["kind"]), str(body["id"]))
            occurred_at = datetime.fromisoformat(body["occurred_at"])
            if occurred_at.utcoffset() is None:
                raise ValueError("Timezone is required")
            attempt = self.headers.get("attempt", 1)
            # isinstance, not type(): a header set in the management panel arrives
            # as pika's LongLong, an int subclass; bool is an int too, but not a number.
            if not isinstance(attempt, int) or isinstance(attempt, bool) or not 1 <= attempt <= 10:
                raise ValueError("Invalid attempt")
            return Event(
                UUID(body["id"]), EventKind(body["kind"]), UUID(body["subject_id"]), occurred_at
            ), attempt
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise InvalidMessage from error


def _properties(headers: dict[str, object], message_id: str | None = None) -> pika.BasicProperties:
    # delivery_mode=2: the message survives a broker restart (with a durable queue
    # and publisher confirms, the third durability setting).
    return pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2,
        headers=headers,
        message_id=message_id,
    )


def _declare(channel: BlockingChannel) -> None:
    channel.exchange_declare(EXCHANGE, "topic", durable=True)
    for queue, keys in BINDINGS.items():
        channel.queue_declare(queue, durable=True)
        for key in keys:
            channel.queue_bind(queue, EXCHANGE, routing_key=key)
        channel.queue_declare(f"{queue}.dead", durable=True)


class RabbitSession:
    def __init__(self, connection: pika.BlockingConnection, channel: BlockingChannel) -> None:
        self._connection = connection
        self._channel = channel

    def idle(self, seconds: float) -> None:
        # Keep servicing heartbeats while the queues are empty.
        self._connection.sleep(seconds)

    def publish(self, event: Event) -> None:
        body = json.dumps(
            {
                "id": str(event.id),
                "kind": event.kind.value,
                "subject_id": str(event.subject_id),
                "occurred_at": event.occurred_at.isoformat(),
            }
        ).encode()
        self._channel.basic_publish(
            EXCHANGE,
            ROUTING_KEYS[event.kind],
            body,
            _properties({"attempt": 1}, message_id=str(event.id)),
            mandatory=True,
        )

    def take(self, queue: str) -> Delivery | None:
        method, properties, body = self._channel.basic_get(queue)
        if method is None:
            return None
        assert method.delivery_tag is not None and properties is not None and body is not None
        return Delivery(method.delivery_tag, body, properties.headers or {})

    def settle(self, queue: str, delivery: Delivery, outcome: Outcome) -> None:
        headers: dict[str, object]
        if isinstance(outcome, Retry):
            destination = f"{queue}.retry.{outcome.delay_seconds}"
            self._channel.queue_declare(
                destination,
                durable=True,
                arguments={
                    "x-message-ttl": outcome.delay_seconds * 1000,
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": queue,
                    "x-queue-type": "quorum",
                    "x-dead-letter-strategy": "at-least-once",
                    "x-overflow": "reject-publish",
                },
            )
            headers = {"attempt": outcome.attempt}
        elif isinstance(outcome, DeadLetter):
            destination = f"{queue}.dead"
            # Enough to decide without the logs: which attempt, why, and when.
            headers = {
                **delivery.headers,
                "failure": outcome.reason,
                "failed_at": datetime.now(UTC).isoformat(),
                "consumer": queue,
            }
        else:
            self._channel.basic_ack(delivery.tag)
            return
        self._channel.basic_publish(
            "", destination, delivery.body, _properties(headers), mandatory=True
        )
        # If republishing fails, closing the connection returns the original to its queue.
        self._channel.basic_ack(delivery.tag)


class RabbitEventBus:
    def __init__(self, url: str) -> None:
        self._url = url

    @contextmanager
    def connect(self) -> Iterator[RabbitSession]:
        params = pika.URLParameters(self._url)
        params.connection_attempts = 1
        params.socket_timeout = 1
        params.stack_timeout = 3
        params.blocked_connection_timeout = 3
        params.heartbeat = 60
        try:
            connection = pika.BlockingConnection(params)
            try:
                channel = connection.channel()
                channel.confirm_delivery()
                _declare(channel)
                yield RabbitSession(connection, channel)
            finally:
                with suppress(AMQPError, OSError):
                    if connection.is_open:
                        connection.close()
        except (AMQPError, OSError) as error:
            raise TemporaryFailure from error

    def publish(self, event: Event) -> None:
        with self.connect() as session:
            session.publish(event)
