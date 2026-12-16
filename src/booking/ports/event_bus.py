"""Messages shared by the API publisher and the event consumers."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID, uuid4

from booking.domain.booking import BookingEvent


class EventKind(StrEnum):
    BOOKING_REQUESTED = "BookingRequested"
    BOOKING_CONFIRMED = "BookingConfirmed"
    BOOKING_DECLINED = "BookingDeclined"
    BOOKING_CANCELLED = "BookingCancelled"
    HOST_APPROVED = "HostApproved"
    HOST_REJECTED = "HostRejected"


@dataclass(frozen=True, slots=True)
class Event:
    id: UUID
    kind: EventKind
    subject_id: UUID
    occurred_at: datetime

    @classmethod
    def from_booking(cls, event: BookingEvent) -> "Event":
        return cls(uuid4(), EventKind(type(event).__name__), event.booking_id, event.occurred_at)


class EventBus(Protocol):
    def publish(self, event: Event) -> None:
        """Publish a committed event to the independent consumers."""


class TemporaryFailure(Exception):
    """The operation may succeed on a later attempt."""


class PermanentFailure(Exception):
    """Repeating the operation with the same input will not help."""
