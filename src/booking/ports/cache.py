"""Shared cache for public host search pages."""

from typing import Protocol


class CacheUnavailable(Exception):
    """The cache cannot be reached; readers may fall back to the database."""


class Cache(Protocol):
    def hosts_generation(self) -> str: ...

    def get(self, key: str) -> str | None: ...

    def put(self, key: str, value: str, ttl_seconds: int) -> None: ...

    def invalidate_hosts(self) -> None:
        """Make existing search pages unreachable without scanning their keys."""
