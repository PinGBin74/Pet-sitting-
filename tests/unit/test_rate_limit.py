"""Request rate limits: sliding window, 429 with Retry-After (ЛР 4Б)."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from booking.api.auth import CurrentUser, current_user
from booking.api.rate_limit import BOOKING_CREATE_LIMIT, RateLimited, RateLimiter


class FakeClock:
    """Monotonic seconds that a test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def limiter(clock: FakeClock) -> RateLimiter:
    return RateLimiter(clock=clock)


async def test_hits_up_to_the_limit_pass(limiter: RateLimiter) -> None:
    for _ in range(5):
        await limiter.check("auth:1.2.3.4", limit=5, window_seconds=60)


async def test_hit_over_the_limit_is_refused_with_time_to_wait(
    limiter: RateLimiter, clock: FakeClock
) -> None:
    for _ in range(5):
        await limiter.check("auth:1.2.3.4", limit=5, window_seconds=60)
        clock.now += 10  # hits at 0, 10, 20, 30, 40 s

    with pytest.raises(RateLimited) as refused:
        await limiter.check("auth:1.2.3.4", limit=5, window_seconds=60)

    # The oldest hit leaves the window at 60 s; now is 50 s.
    assert refused.value.retry_after == 10
    assert refused.value.headers == {"Retry-After": "10"}


async def test_window_slides_and_refused_hits_are_not_counted(
    limiter: RateLimiter, clock: FakeClock
) -> None:
    for _ in range(5):
        await limiter.check("auth:1.2.3.4", limit=5, window_seconds=60)
    with pytest.raises(RateLimited):
        await limiter.check("auth:1.2.3.4", limit=5, window_seconds=60)

    clock.now += 60

    await limiter.check("auth:1.2.3.4", limit=5, window_seconds=60)


async def test_keys_are_counted_separately(limiter: RateLimiter) -> None:
    for _ in range(5):
        await limiter.check("auth:1.2.3.4", limit=5, window_seconds=60)

    await limiter.check("auth:5.6.7.8", limit=5, window_seconds=60)
    await limiter.check("bookings:create:1.2.3.4", limit=5, window_seconds=60)


async def test_idle_keys_are_forgotten(limiter: RateLimiter, clock: FakeClock) -> None:
    for n in range(100):
        await limiter.check(f"auth:10.0.0.{n}", limit=5, window_seconds=60)

    clock.now += 61
    await limiter.check("auth:1.2.3.4", limit=5, window_seconds=60)

    assert list(limiter._hits) == ["auth:1.2.3.4"]


def test_retry_after_is_at_least_one_second() -> None:
    assert RateLimited(retry_after=0.2).headers == {"Retry-After": "1"}


def test_booking_requests_over_the_limit_get_429(client: TestClient) -> None:
    limit, _ = BOOKING_CREATE_LIMIT
    # No database here: the scenario is never reached, the body is invalid.
    client.app.dependency_overrides[current_user] = lambda: CurrentUser(  # type: ignore[attr-defined]
        id=str(uuid4()), role="user"
    )
    body = {
        "host_id": str(uuid4()),
        "pet_id": str(uuid4()),
        "check_in": "bad",  # rejected by body validation: the limit is checked first
        "check_out": "bad",
    }
    for _ in range(limit):
        assert client.post("/v1/bookings", json=body).status_code == 422

    response = client.post("/v1/bookings", json=body)

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["content-type"] == "application/problem+json"
