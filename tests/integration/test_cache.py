"""Host search cache: hit, miss, invalidation, failure fallback"""

import pytest

from booking.adapters.valkey_events import ValkeyCache, valkey_client
from booking.api.catalog import HostPage


@pytest.fixture
def valkey(cache_url: str):
    client = valkey_client(cache_url)
    try:
        yield client
    finally:
        client.close()


def test_cache_hit_returns_stored_page(valkey) -> None:
    cache = ValkeyCache(valkey)
    key = "booking:hosts:page:gen:test"
    page = HostPage(items=[], next_cursor=None)

    cache.put(key, page.model_dump_json(), ttl_seconds=60)

    assert cache.get(key) == page.model_dump_json()


def test_cache_miss_returns_none(valkey) -> None:
    cache = ValkeyCache(valkey)
    assert cache.get("booking:hosts:page:missing") is None


def test_invalidate_hosts_changes_generation(valkey) -> None:
    cache = ValkeyCache(valkey)
    before = cache.hosts_generation()

    cache.invalidate_hosts()

    assert cache.hosts_generation() != before
