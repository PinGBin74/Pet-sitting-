"""Leases and completion marks are scoped to one consumer and event."""

from enum import Enum, auto
from typing import Protocol
from uuid import UUID


class Claim(Enum):
    ACQUIRED = auto()
    BUSY = auto()
    PROCESSED = auto()


class ProcessedEvents(Protocol):
    def claim(self, consumer: str, event_id: UUID, token: str, lease_seconds: int) -> Claim: ...

    def complete(self, consumer: str, event_id: UUID, token: str, ttl_seconds: int) -> bool:
        """Mark success only while this token still owns the lease."""

    def release(self, consumer: str, event_id: UUID, token: str) -> None:
        """Remove the lease only if it still belongs to this token."""
