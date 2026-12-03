"""Verified hosts kept in memory until the Hosts context has its own storage (LR 4A)."""

from uuid import UUID

from booking.ports import BookableHost


class InMemoryHostDirectory:
    """Implements `HostDirectory`. Only verified hosts are added here."""

    def __init__(self) -> None:
        self._hosts: dict[UUID, BookableHost] = {}

    def add(self, host: BookableHost) -> None:
        """Register a host that a moderator has approved."""
        self._hosts[host.host_id] = host

    async def find_verified(self, host_id: UUID) -> BookableHost | None:
        return self._hosts.get(host_id)
