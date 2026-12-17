"""Capacity rule (FR-06, ADR-0005).

Not an invariant of one booking: it needs the host's other confirmed bookings.
The rule itself is pure; the scenario loads the bookings and calls it.
"""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date

from booking.domain.booking.stay_period import StayPeriod


def free_places(period: StayPeriod, capacity: int, confirmed: Iterable[StayPeriod]) -> int:
    """Places free on every night of `period`: capacity less the busiest night.

    Only confirmed bookings count: a request does not hold capacity (ADR-0005).
    """
    if capacity <= 0:
        return 0

    # Occupancy changes only on check-in/check-out dates, regardless of the
    # requested horizon. Clamp to the request and combine same-day changes:
    # checkout and the next check-in on that date never occupy two places.
    changes: dict[date, int] = defaultdict(int)
    for stay in confirmed:
        if stay.overlaps(period):
            changes[max(stay.check_in, period.check_in)] += 1
            changes[min(stay.check_out, period.check_out)] -= 1

    occupied = busiest = 0
    for boundary in sorted(changes):
        occupied += changes[boundary]
        busiest = max(busiest, occupied)
    return max(capacity - busiest, 0)


def has_free_capacity(period: StayPeriod, capacity: int, confirmed: Iterable[StayPeriod]) -> bool:
    """True if on every night of `period` fewer than `capacity` confirmed stays overlap."""
    return free_places(period, capacity, confirmed) > 0
