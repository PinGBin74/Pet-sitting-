from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import combinations_with_replacement
from uuid import UUID

import pytest

from booking.domain.booking import (
    REQUEST_TTL,
    Booking,
    BookingCancelled,
    BookingConfirmed,
    BookingDeclined,
    BookingRequested,
    BookingStateError,
    BookingStatus,
    Cancellation,
    InvalidStayPeriodError,
    PetSnapshot,
    Species,
    StayPeriod,
    StayPhase,
    has_free_capacity,
)

BOOKING_ID = UUID(int=1)
OWNER_ID = UUID(int=2)
HOST_ID = UUID(int=3)
NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)
PET = PetSnapshot(
    pet_id=UUID(int=4),
    species=Species.CAT,
    breed="Сибирская",
    weight_kg=Decimal("4.2"),
    vaccinated_on=date(2026, 5, 1),
)
PERIOD = StayPeriod(date(2026, 12, 20), date(2026, 12, 24))


def requested() -> Booking:
    return Booking.request(
        booking_id=BOOKING_ID,
        owner_id=OWNER_ID,
        host_id=HOST_ID,
        pet=PET,
        period=PERIOD,
        now=NOW,
    )


def restored(
    status: BookingStatus,
    *,
    booking_id: UUID = BOOKING_ID,
    decided_at: datetime | None = None,
    cancellation: Cancellation | None = None,
) -> Booking:
    return Booking(
        booking_id=booking_id,
        owner_id=OWNER_ID,
        host_id=HOST_ID,
        pet=PET,
        period=PERIOD,
        status=status,
        requested_at=NOW,
        decided_at=decided_at,
        cancellation=cancellation,
    )


def period(start: int, end: int) -> StayPeriod:
    return StayPeriod(date(2026, 12, start), date(2026, 12, end))


def test_request_preserves_fields_and_emits_full_event() -> None:
    booking = requested()

    assert booking.id == BOOKING_ID
    assert booking.owner_id == OWNER_ID
    assert booking.host_id == HOST_ID
    assert booking.pet == PET
    assert booking.period == PERIOD
    assert booking.requested_at == NOW
    assert booking.decided_at is None
    assert booking.cancellation is None
    assert booking.stored_status is BookingStatus.REQUESTED
    assert booking.status_at(NOW) is BookingStatus.REQUESTED
    assert timedelta(hours=48) == REQUEST_TTL
    assert booking.expires_at == NOW + timedelta(hours=48)
    assert booking.pull_events() == [
        BookingRequested(
            booking_id=BOOKING_ID,
            host_id=HOST_ID,
            owner_id=OWNER_ID,
            period=PERIOD,
            occurred_at=NOW,
        )
    ]
    assert booking.pull_events() == []


def test_restore_preserves_decision_and_cancellation_without_events() -> None:
    decision = NOW + timedelta(hours=1)
    cancellation = Cancellation(
        cancelled_by=OWNER_ID,
        cancelled_at=NOW + timedelta(hours=2),
        reason="Поездка отменена",
    )

    booking = restored(
        BookingStatus.CANCELLED,
        decided_at=decision,
        cancellation=cancellation,
    )

    assert booking.id == BOOKING_ID
    assert booking.owner_id == OWNER_ID
    assert booking.host_id == HOST_ID
    assert booking.pet == PET
    assert booking.period == PERIOD
    assert booking.requested_at == NOW
    assert booking.decided_at == decision
    assert booking.cancellation == cancellation
    assert booking.stored_status is BookingStatus.CANCELLED
    assert booking.pull_events() == []


@pytest.mark.parametrize(
    ("offset", "expected"),
    [
        (timedelta(hours=48, microseconds=-1), BookingStatus.REQUESTED),
        (timedelta(hours=48), BookingStatus.EXPIRED),
        (timedelta(hours=48, microseconds=1), BookingStatus.EXPIRED),
    ],
)
def test_expiry_boundary(offset: timedelta, expected: BookingStatus) -> None:
    booking = requested()
    booking.pull_events()

    assert booking.status_at(NOW + offset) is expected
    assert booking.stored_status is BookingStatus.REQUESTED
    assert booking.decided_at is None
    assert booking.cancellation is None
    assert booking.pull_events() == []


@pytest.mark.parametrize(
    "status",
    [
        BookingStatus.CONFIRMED,
        BookingStatus.DECLINED,
        BookingStatus.CANCELLED,
        BookingStatus.EXPIRED,
    ],
)
@pytest.mark.parametrize("offset", [timedelta(), timedelta(hours=48), timedelta(days=30)])
def test_other_statuses_do_not_change_with_time(
    status: BookingStatus,
    offset: timedelta,
) -> None:
    booking = restored(status)

    assert booking.status_at(NOW + offset) is status
    assert booking.stored_status is status


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("confirm", BookingStatus.CONFIRMED),
        ("decline", BookingStatus.DECLINED),
    ],
)
def test_decision_immediately_before_expiry_emits_full_event(
    action: str,
    expected: BookingStatus,
) -> None:
    booking = requested()
    initial_events = booking.pull_events()
    moment = NOW + timedelta(hours=48, microseconds=-1)

    getattr(booking, action)(moment)

    event = (
        BookingConfirmed(
            booking_id=BOOKING_ID,
            host_id=HOST_ID,
            owner_id=OWNER_ID,
            period=PERIOD,
            occurred_at=moment,
        )
        if action == "confirm"
        else BookingDeclined(
            booking_id=BOOKING_ID,
            owner_id=OWNER_ID,
            occurred_at=moment,
        )
    )

    assert booking.stored_status is expected
    assert booking.status_at(NOW + timedelta(days=30)) is expected
    assert booking.decided_at == moment
    assert booking.cancellation is None
    assert booking.pull_events() == [event]
    assert booking.pull_events() == []
    assert initial_events == [
        BookingRequested(
            booking_id=BOOKING_ID,
            host_id=HOST_ID,
            owner_id=OWNER_ID,
            period=PERIOD,
            occurred_at=NOW,
        )
    ]


@pytest.mark.parametrize("action", ["confirm", "decline", "cancel"])
@pytest.mark.parametrize(
    ("stored_status", "offset", "effective_status"),
    [
        (BookingStatus.REQUESTED, timedelta(hours=48), BookingStatus.EXPIRED),
        (BookingStatus.REQUESTED, timedelta(hours=49), BookingStatus.EXPIRED),
        (BookingStatus.DECLINED, timedelta(hours=1), BookingStatus.DECLINED),
        (BookingStatus.EXPIRED, timedelta(hours=1), BookingStatus.EXPIRED),
    ],
)
def test_forbidden_commands_preserve_state(
    action: str,
    stored_status: BookingStatus,
    offset: timedelta,
    effective_status: BookingStatus,
) -> None:
    booking = restored(stored_status)
    moment = NOW + offset

    with pytest.raises(BookingStateError) as caught:
        if action == "cancel":
            booking.cancel(by=OWNER_ID, now=moment)
        else:
            getattr(booking, action)(moment)

    error = caught.value
    assert error.booking_id == BOOKING_ID
    assert error.status is effective_status
    assert error.action == action
    assert str(error) == (f"Cannot {action} booking {BOOKING_ID} in status {effective_status!r}")
    assert booking.stored_status is stored_status
    assert booking.decided_at is None
    assert booking.cancellation is None
    assert booking.pull_events() == []


@pytest.mark.parametrize("action", ["confirm", "decline"])
@pytest.mark.parametrize("status", [BookingStatus.CONFIRMED, BookingStatus.CANCELLED])
def test_decisions_are_forbidden_after_confirmation_or_cancellation(
    action: str,
    status: BookingStatus,
) -> None:
    decision = NOW + timedelta(minutes=10)
    booking = restored(status, decided_at=decision)

    with pytest.raises(BookingStateError) as caught:
        getattr(booking, action)(NOW + timedelta(hours=1))

    assert caught.value.booking_id == BOOKING_ID
    assert caught.value.status is status
    assert caught.value.action == action
    assert booking.stored_status is status
    assert booking.decided_at == decision
    assert booking.pull_events() == []


@pytest.mark.parametrize("confirmed", [False, True])
@pytest.mark.parametrize("reason", [None, "", "Поездка отменена"])
def test_cancellation_records_fields_and_is_idempotent(
    confirmed: bool,
    reason: str | None,
) -> None:
    booking = requested()
    decision = NOW + timedelta(minutes=10) if confirmed else None
    if decision is not None:
        booking.confirm(decision)
    booking.pull_events()
    moment = NOW + timedelta(hours=1)

    booking.cancel(by=OWNER_ID, now=moment, reason=reason)

    expected = Cancellation(
        cancelled_by=OWNER_ID,
        cancelled_at=moment,
        reason=reason,
    )
    assert booking.cancellation == expected
    assert booking.decided_at == decision
    assert booking.stored_status is BookingStatus.CANCELLED
    assert booking.status_at(NOW + timedelta(days=30)) is BookingStatus.CANCELLED
    assert booking.pull_events() == [
        BookingCancelled(
            booking_id=BOOKING_ID,
            host_id=HOST_ID,
            occurred_at=moment,
        )
    ]

    booking.cancel(
        by=HOST_ID,
        now=NOW + timedelta(days=30),
        reason="Другая причина",
    )

    assert booking.cancellation == expected
    assert booking.decided_at == decision
    assert booking.pull_events() == []


def test_cancel_uses_default_reason() -> None:
    booking = requested()

    booking.cancel(by=OWNER_ID, now=NOW)

    assert booking.cancellation == Cancellation(
        cancelled_by=OWNER_ID,
        cancelled_at=NOW,
        reason=None,
    )


def test_events_accumulate_in_order_and_are_returned_once() -> None:
    booking = requested()
    confirmed_at = NOW + timedelta(minutes=10)
    cancelled_at = NOW + timedelta(minutes=20)

    booking.confirm(confirmed_at)
    booking.cancel(by=OWNER_ID, now=cancelled_at)

    events = booking.pull_events()

    assert events == [
        BookingRequested(
            booking_id=BOOKING_ID,
            host_id=HOST_ID,
            owner_id=OWNER_ID,
            period=PERIOD,
            occurred_at=NOW,
        ),
        BookingConfirmed(
            booking_id=BOOKING_ID,
            host_id=HOST_ID,
            owner_id=OWNER_ID,
            period=PERIOD,
            occurred_at=confirmed_at,
        ),
        BookingCancelled(
            booking_id=BOOKING_ID,
            host_id=HOST_ID,
            occurred_at=cancelled_at,
        ),
    ]
    assert booking.pull_events() == []
    assert len(events) == 3


def test_booking_identity_hash_and_representation() -> None:
    booking = requested()
    same = restored(BookingStatus.CONFIRMED)
    other = restored(BookingStatus.REQUESTED, booking_id=UUID(int=99))

    assert booking == same
    assert booking != other
    assert booking != BOOKING_ID
    assert booking != object()
    assert hash(booking) == hash(BOOKING_ID)
    assert len({booking, same}) == 1
    assert repr(booking) == (f"Booking(id={BOOKING_ID}, status=requested, period={PERIOD})")


@pytest.mark.parametrize(("start", "end"), [(20, 20), (21, 20)])
def test_invalid_period_is_rejected(start: int, end: int) -> None:
    with pytest.raises(InvalidStayPeriodError) as caught:
        period(start, end)

    assert str(caught.value) == (
        f"Check-out {date(2026, 12, end)} must be after check-in {date(2026, 12, start)}"
    )


def test_nights_cross_month_and_year_boundaries() -> None:
    stay = StayPeriod(date(2026, 12, 31), date(2027, 1, 3))

    assert stay.nights == 3
    assert list(stay.each_night()) == [
        date(2026, 12, 31),
        date(2027, 1, 1),
        date(2027, 1, 2),
    ]
    assert period(20, 21).nights == 1


@pytest.mark.parametrize(
    ("day", "included"),
    [(19, False), (20, True), (21, True), (22, True), (23, False), (24, False)],
)
def test_night_membership_boundaries(day: int, included: bool) -> None:
    assert period(20, 23).includes_night(date(2026, 12, day)) is included


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (17, 19, False),
        (18, 20, False),
        (19, 21, True),
        (20, 23, True),
        (21, 22, True),
        (19, 24, True),
        (22, 24, True),
        (23, 25, False),
        (24, 26, False),
    ],
)
def test_overlap_is_symmetric(start: int, end: int, expected: bool) -> None:
    first = period(20, 23)
    second = period(start, end)

    assert first.overlaps(second) is expected
    assert second.overlaps(first) is expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (19, StayPhase.UPCOMING),
        (20, StayPhase.ONGOING),
        (22, StayPhase.ONGOING),
        (23, StayPhase.COMPLETED),
        (24, StayPhase.COMPLETED),
    ],
)
def test_stay_phase_boundaries(day: int, expected: StayPhase) -> None:
    assert period(20, 23).phase(date(2026, 12, day)) is expected


@pytest.mark.parametrize("capacity", [-2, -1, 0])
def test_nonpositive_capacity_is_unavailable(capacity: int) -> None:
    assert has_free_capacity(period(20, 23), capacity, []) is False


def test_capacity_matches_independent_nightly_calculation() -> None:
    base = date(2026, 12, 20)
    intervals = [
        StayPeriod(base + timedelta(days=start), base + timedelta(days=end))
        for start in range(4)
        for end in range(start + 1, 5)
    ]

    for count in range(3):
        for stays in combinations_with_replacement(intervals, count):
            for target in intervals:
                for capacity in range(5):
                    expected = all(
                        sum(
                            stay.check_in <= base + timedelta(days=offset) < stay.check_out
                            for stay in stays
                        )
                        < capacity
                        for offset in range(
                            (target.check_in - base).days,
                            (target.check_out - base).days,
                        )
                    )

                    actual = has_free_capacity(
                        target,
                        capacity,
                        iter(reversed(stays)),
                    )

                    assert actual is expected, (target, capacity, stays)


def test_capacity_counts_each_night_and_combines_same_day_changes() -> None:
    stays = [period(22, 24), period(20, 22)]

    assert has_free_capacity(period(20, 24), 2, iter(stays)) is True
    assert has_free_capacity(period(20, 24), 1, iter(stays)) is False


def test_capacity_ignores_stays_outside_requested_period() -> None:
    stays = [
        period(10, 15),
        period(15, 20),
        period(23, 25),
        period(25, 28),
    ]

    assert has_free_capacity(period(20, 23), 1, iter(stays)) is True


def test_capacity_handles_large_date_range() -> None:
    target = StayPeriod(date(2026, 12, 20), date.max)
    stays = [StayPeriod(date(3000, 1, 1), date(4000, 1, 1))]

    assert has_free_capacity(target, 1, stays) is False
    assert has_free_capacity(target, 2, stays) is True
