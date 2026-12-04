"""Fields required by the authored API survive migration and restart."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session

from booking.migrate import migrate
from booking.storage import HostRow, IdempotencyRow, UserRow, build_engine


def test_host_about_decision_and_idempotency_age_survive_reopening(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'contract.db'}"
    engine = build_engine(url)
    migrate(engine)
    user_id, host_id = str(uuid4()), str(uuid4())
    decided_at = datetime.now(UTC)
    try:
        with Session(engine) as session:
            session.add(
                UserRow(
                    id=user_id,
                    email="host@example.org",
                    display_name="Host",
                    password_hash="unused",
                )
            )
            session.flush()
            session.add(
                HostRow(
                    id=host_id,
                    user_id=user_id,
                    district="Central",
                    capacity=2,
                    price_per_night=500,
                    about="Enclosed garden",
                    status="approved",
                    decided_at=decided_at,
                )
            )
            session.add(
                IdempotencyRow(
                    user_id=user_id,
                    key="example-key",
                    request_hash="hash",
                    response={},
                    location="/v1/bookings/example",
                )
            )
            session.commit()
    finally:
        engine.dispose()
    reopened = build_engine(url)
    try:
        with Session(reopened) as session:
            host = session.get(HostRow, host_id)
            saved_key = session.get(IdempotencyRow, (user_id, "example-key"))
            assert host and host.about == "Enclosed garden"
            assert host.decided_at == decided_at
            assert saved_key and saved_key.created_at.tzinfo == UTC
    finally:
        reopened.dispose()
