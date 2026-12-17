"""Capacity rule: confirmed stays per night never exceed capacity (FR-06)."""

from datetime import date
from itertools import combinations_with_replacement
from time import perf_counter

import pytest

from booking.domain.booking import StayPeriod, free_places, has_free_capacity


def period(check_in_day: int, check_out_day: int) -> StayPeriod:
    return StayPeriod(date(2026, 11, check_in_day), date(2026, 11, check_out_day))


def test_host_without_bookings_is_free() -> None:
    assert has_free_capacity(period(10, 14), capacity=1, confirmed=[])


@pytest.mark.parametrize(
    ("confirmed", "free"),
    [
        ([], 3),
        ([period(10, 12)], 2),  # one stay on the first nights only
        ([period(10, 12), period(12, 14)], 2),  # back to back: never two at once
        ([period(9, 11), period(10, 13), period(12, 20)], 1),  # busiest night counts
        ([period(1, 30)] * 4, 0),  # never below zero
    ],
)
def test_free_places_is_capacity_less_the_busiest_night(
    confirmed: list[StayPeriod], free: int
) -> None:
    assert free_places(period(10, 14), capacity=3, confirmed=confirmed) == free


def test_one_busy_night_makes_host_unavailable() -> None:  # AC-04.3
    assert not has_free_capacity(period(12, 16), capacity=1, confirmed=[period(10, 14)])


def test_touching_stay_does_not_block() -> None:  # AC-04.4
    assert has_free_capacity(period(14, 16), capacity=1, confirmed=[period(10, 14)])


@pytest.mark.parametrize(("capacity", "free"), [(2, False), (3, True)])
def test_capacity_boundary(capacity: int, free: bool) -> None:  # AC-06.4
    confirmed = [period(10, 14), period(11, 13)]

    assert has_free_capacity(period(12, 13), capacity, confirmed) is free


def test_occupancy_is_counted_per_night_not_per_period() -> None:
    # Two stays that do not meet: never more than one pet on the same night.
    confirmed = [period(10, 12), period(12, 14)]

    assert has_free_capacity(period(10, 14), capacity=2, confirmed=confirmed)
    assert not has_free_capacity(period(10, 14), capacity=1, confirmed=confirmed)


def test_maximum_date_horizon_fits_search_budget() -> None:
    """One host must not spend the public search budget walking millions of nights."""
    request = StayPeriod(date(2026, 11, 10), date.max)
    confirmed = [StayPeriod(date(3000, 1, 1), date(4000, 1, 1))]

    started = perf_counter()
    free = has_free_capacity(request, capacity=2, confirmed=confirmed)
    elapsed = perf_counter() - started

    assert free
    assert elapsed < 0.3, f"One host took {elapsed:.3f}s of the 300ms search budget"


def test_small_period_combinations_match_nightly_capacity_oracle() -> None:
    """Exhaust all intervals, repetitions, and adjacency on a five-night calendar."""
    periods = [period(start, end) for start in range(10, 15) for end in range(start + 1, 16)]
    for count in range(4):
        for confirmed in combinations_with_replacement(periods, count):
            for request in periods:
                for capacity in range(5):
                    expected = all(
                        sum(stay.includes_night(night) for stay in confirmed) < capacity
                        for night in request.each_night()
                    )
                    assert has_free_capacity(request, capacity, iter(confirmed)) == expected, (
                        request,
                        capacity,
                        confirmed,
                    )
