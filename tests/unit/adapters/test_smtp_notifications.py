import smtplib
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from booking.adapters.smtp_notifications import SmtpNotifications
from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.storage import Base, BookingRow, HostRow, PetRow, UserRow, build_engine


@pytest.fixture
def stored_parties() -> Iterator[tuple[Engine, str, str]]:
    engine = build_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            owner = UserRow(email="owner@example.test", display_name="Owner")
            carer = UserRow(email="carer@example.test", display_name="Carer")
            session.add_all((owner, carer))
            session.flush()
            host = HostRow(user_id=carer.id, district="Central", price_per_night=500, capacity=1)
            pet = PetRow(owner_id=owner.id, breed="Mixed", weight_kg=4, species="cat")
            session.add_all((host, pet))
            session.flush()
            booking = BookingRow(
                owner_id=owner.id,
                host_id=host.id,
                pet_id=pet.id,
                pet_snapshot={},
                check_in=date.today(),
                check_out=date.today() + timedelta(days=1),
            )
            session.add(booking)
            session.flush()
            ids = booking.id, host.id
            session.commit()
        yield engine, *ids
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("kind", "is_verification", "address"),
    [
        (EventKind.BOOKING_REQUESTED, False, "carer@example.test"),
        (EventKind.BOOKING_CONFIRMED, False, "owner@example.test"),
        (EventKind.HOST_REJECTED, True, "carer@example.test"),
    ],
)
def test_mail_goes_to_the_correct_party(
    stored_parties: tuple[Engine, str, str],
    monkeypatch: pytest.MonkeyPatch,
    kind: EventKind,
    is_verification: bool,
    address: str,
) -> None:
    engine, booking_id, host_id = stored_parties
    connector = Mock()
    monkeypatch.setattr(smtplib, "SMTP", connector)
    subject_id = UUID(host_id if is_verification else booking_id)
    event = Event(uuid4(), kind, subject_id, datetime.now(UTC))
    SmtpNotifications(engine, "test", 1025)(event)
    smtp = connector.return_value
    message = smtp.send_message.call_args.args[0]
    assert message["To"] == address
    assert str(event.id) in message["Message-ID"]
    smtp.close.assert_called_once()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (smtplib.SMTPRecipientsRefused({"carer@example.test": (450, b"later")}), TemporaryFailure),
        (smtplib.SMTPRecipientsRefused({"carer@example.test": (550, b"gone")}), PermanentFailure),
        (smtplib.SMTPDataError(451, b"later"), TemporaryFailure),
        (smtplib.SMTPDataError(554, b"refused"), PermanentFailure),
        (OSError("relay offline"), TemporaryFailure),
    ],
)
def test_smtp_failures_keep_the_correct_retry_policy(
    stored_parties: tuple[Engine, str, str],
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected: type[Exception],
) -> None:
    engine, booking_id, _ = stored_parties
    connector = Mock()
    connector.return_value.send_message.side_effect = error
    monkeypatch.setattr(smtplib, "SMTP", connector)
    with pytest.raises(expected):
        SmtpNotifications(engine, "test", 1025)(
            Event(uuid4(), EventKind.BOOKING_REQUESTED, UUID(booking_id), datetime.now(UTC))
        )


def test_stale_event_with_no_recipient_fails_permanently(
    stored_parties: tuple[Engine, str, str],
) -> None:
    engine, _, _ = stored_parties
    with pytest.raises(PermanentFailure):
        SmtpNotifications(engine, "test", 1025)(
            Event(uuid4(), EventKind.BOOKING_REQUESTED, uuid4(), datetime.now(UTC))
        )
