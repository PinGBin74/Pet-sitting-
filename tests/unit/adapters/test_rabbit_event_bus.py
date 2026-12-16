from datetime import UTC, datetime
from unittest.mock import Mock, call
from uuid import uuid4

import pytest
from pika.exceptions import AMQPConnectionError

from booking.adapters.rabbit_event_bus import CACHE_QUEUE, MAIL_QUEUE, RabbitEventBus
from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.services.event_delivery import DeadLetter, Retry


def test_a_delivery_is_acked_only_after_the_retry_or_dead_letter_is_confirmed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = Mock()
    channel = connection.channel.return_value
    monkeypatch.setattr("pika.BlockingConnection", Mock(return_value=connection))
    bus = RabbitEventBus("amqp://guest:guest@127.0.0.1/")
    event = Event(uuid4(), EventKind.BOOKING_REQUESTED, uuid4(), datetime.now(UTC))

    with bus.connect() as broker:
        broker.publish(event)
        assert call.queue_bind(MAIL_QUEUE, "booking.events") in channel.method_calls
        assert call.queue_bind(CACHE_QUEUE, "booking.events") in channel.method_calls

        _, _, body, properties = channel.basic_publish.call_args.args
        channel.basic_get.return_value = (Mock(delivery_tag=7), properties, body)
        delivery = broker.take(MAIL_QUEUE)
        assert delivery is not None
        assert delivery.decode() == (event, 1)
        channel.reset_mock()
        broker.settle(MAIL_QUEUE, delivery, Retry(2, 3))
        assert channel.queue_declare.call_args.kwargs["arguments"]["x-message-ttl"] == 3000
        assert channel.basic_publish.call_args.args[1] == f"{MAIL_QUEUE}.retry.3"
        assert channel.basic_publish.call_args.args[3].headers["attempt"] == 2
        assert channel.method_calls[-1] == call.basic_ack(7)

        channel.reset_mock()
        channel.basic_publish.side_effect = AMQPConnectionError
        with pytest.raises(AMQPConnectionError):
            broker.settle(MAIL_QUEUE, delivery, DeadLetter("MailRejected"))
        assert channel.basic_publish.call_args.args[1] == f"{MAIL_QUEUE}.dead"
        channel.basic_ack.assert_not_called()


def test_broker_outage_is_temporary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pika.BlockingConnection", Mock(side_effect=AMQPConnectionError))
    bus = RabbitEventBus("amqp://guest:guest@127.0.0.1/")
    with pytest.raises(TemporaryFailure), bus.connect():
        pytest.fail("No connection should have been opened")


def test_malformed_delivery_has_no_retryable_event(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = Mock()
    channel = connection.channel.return_value
    channel.basic_get.side_effect = [
        (None, None, None),
        (Mock(delivery_tag=1), Mock(headers=None), b"invalid JSON"),
    ]
    monkeypatch.setattr("pika.BlockingConnection", Mock(return_value=connection))
    with RabbitEventBus("amqp://guest:guest@127.0.0.1/").connect() as broker:
        assert broker.take(CACHE_QUEUE) is None
        delivery = broker.take(CACHE_QUEUE)
        assert delivery is not None
        with pytest.raises(PermanentFailure):
            delivery.decode()
