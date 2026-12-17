"""Retry policy and deduplication for independent event consumers."""

from collections.abc import Callable
from dataclasses import dataclass
from random import randint
from uuid import uuid4

from booking.ports.event_bus import Event, PermanentFailure, TemporaryFailure
from booking.ports.processed_events import Claim, ProcessedEvents


@dataclass(frozen=True, slots=True)
class Retry:
    attempt: int
    delay_seconds: int


@dataclass(frozen=True, slots=True)
class DeadLetter:
    reason: str


@dataclass(frozen=True, slots=True)
class AlreadyProcessed:
    """A repeated delivery of an event this consumer has handled: acknowledged, not redone."""


# None: handled now. Every outcome but Retry and DeadLetter is acknowledged.
type Outcome = Retry | DeadLetter | AlreadyProcessed | None


def _reason(error: Exception) -> str:
    """The failure's kind, with its detail when it carries one (never message text)."""
    return f"{type(error).__name__}: {error}" if error.args else type(error).__name__


@dataclass(frozen=True, slots=True)
class EventDelivery:
    processed: ProcessedEvents
    max_attempts: int
    lease_seconds: int
    completed_ttl_seconds: int

    def _retry(self, attempt: int, error: TemporaryFailure) -> Retry | DeadLetter:
        if attempt >= self.max_attempts:
            return DeadLetter(_reason(error))
        # Equal jitter. Rounded to whole seconds for RabbitMQ's delay queues.
        base = min(2 ** (attempt - 1), 16)
        return Retry(attempt + 1, base + randint(0, base))

    def handle(
        self, consumer: str, event: Event, attempt: int, handler: Callable[[Event], None]
    ) -> Outcome:
        token = uuid4().hex
        try:
            claim = self.processed.claim(consumer, event.id, token, self.lease_seconds)
        except TemporaryFailure as error:
            return self._retry(attempt, error)
        if claim is Claim.PROCESSED:
            return AlreadyProcessed()
        if claim is Claim.BUSY:
            return Retry(attempt, 2)

        try:
            handler(event)
        except PermanentFailure as error:
            self.processed.release(consumer, event.id, token)
            return DeadLetter(_reason(error))
        except TemporaryFailure as error:
            self.processed.release(consumer, event.id, token)
            return self._retry(attempt, error)
        if self.processed.complete(consumer, event.id, token, self.completed_ttl_seconds):
            return None
        # The lease expired during handling. Let its current owner finish.
        return Retry(attempt, 2)
