"""Valkey adapters for host search and atomic per-consumer event leases."""

from typing import cast
from uuid import UUID, uuid4

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from booking.ports.cache import CacheUnavailable
from booking.ports.event_bus import TemporaryFailure
from booking.ports.processed_events import Claim

_HOSTS_GENERATION = "booking:hosts:generation"

_CLAIM = """
local value = redis.call('GET', KEYS[1])
if value == 'done' then return 2 end
if value then return 1 end
redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
return 0
"""
_COMPLETE = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('SET', KEYS[1], 'done', 'EX', ARGV[2])
return 1
"""
_RELEASE = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
return redis.call('DEL', KEYS[1])
"""


def valkey_client(url: str) -> Redis:
    return Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
        retry=Retry(NoBackoff(), 0),
    )


class ValkeyCache:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def hosts_generation(self) -> str:
        return self.get(_HOSTS_GENERATION) or "0"

    def get(self, key: str) -> str | None:
        try:
            return cast(str | None, self._client.get(key))
        except RedisError as error:
            raise CacheUnavailable from error

    def put(self, key: str, value: str, ttl_seconds: int) -> None:
        try:
            self._client.set(key, value, ex=ttl_seconds)
        except RedisError as error:
            raise CacheUnavailable from error

    def invalidate_hosts(self) -> None:
        try:
            self._client.set(_HOSTS_GENERATION, uuid4().hex)
        except RedisError as error:
            raise CacheUnavailable from error


class ValkeyProcessedEvents:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def _eval(self, script: str, consumer: str, event_id: UUID, *args: str | int) -> int:
        try:
            return cast(
                int, self._client.eval(script, 1, f"booking:processed:{consumer}:{event_id}", *args)
            )
        except RedisError as error:
            raise TemporaryFailure from error

    def claim(self, consumer: str, event_id: UUID, token: str, lease_seconds: int) -> Claim:
        result = self._eval(_CLAIM, consumer, event_id, token, lease_seconds)
        return (Claim.ACQUIRED, Claim.BUSY, Claim.PROCESSED)[result]

    def complete(self, consumer: str, event_id: UUID, token: str, ttl_seconds: int) -> bool:
        return bool(self._eval(_COMPLETE, consumer, event_id, token, ttl_seconds))

    def release(self, consumer: str, event_id: UUID, token: str) -> None:
        self._eval(_RELEASE, consumer, event_id, token)
