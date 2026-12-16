"""Resolve recipients from committed rows and send mail to the configured relay."""

import smtplib
from email.message import EmailMessage

from sqlalchemy import Engine, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from booking.ports.event_bus import Event, EventKind, PermanentFailure, TemporaryFailure
from booking.storage import BookingRow, HostRow, UserRow

_SUBJECTS = {
    EventKind.BOOKING_REQUESTED: "Новый запрос на передержку",
    EventKind.BOOKING_CONFIRMED: "Бронь подтверждена",
    EventKind.BOOKING_DECLINED: "Бронь отклонена",
    EventKind.BOOKING_CANCELLED: "Бронь отменена",
    EventKind.HOST_APPROVED: "Профиль хоста одобрен",
    EventKind.HOST_REJECTED: "Профиль хоста отклонён",
}
_VERIFICATION = {EventKind.HOST_APPROVED, EventKind.HOST_REJECTED}


def _recipient(session: Session, event: Event) -> str | None:
    subject_id = str(event.subject_id)
    if event.kind in _VERIFICATION:
        query = select(UserRow.email).join(HostRow, HostRow.user_id == UserRow.id)
        return session.scalar(query.where(HostRow.id == subject_id))
    if event.kind in (EventKind.BOOKING_REQUESTED, EventKind.BOOKING_CANCELLED):
        query = (
            select(UserRow.email)
            .join(HostRow, HostRow.user_id == UserRow.id)
            .join(BookingRow, BookingRow.host_id == HostRow.id)
        )
    else:
        query = select(UserRow.email).join(BookingRow, BookingRow.owner_id == UserRow.id)
    return session.scalar(query.where(BookingRow.id == subject_id))


class MissingRecipient(PermanentFailure):
    pass


class MailRejected(PermanentFailure):
    pass


class MailUnavailable(TemporaryFailure):
    pass


class SmtpNotifications:
    def __init__(self, engine: Engine, host: str, port: int) -> None:
        self._engine = engine
        self._host = host
        self._port = port

    def __call__(self, event: Event) -> None:
        try:
            with Session(self._engine) as session:
                recipient = _recipient(session, event)
        except DBAPIError as error:
            raise MailUnavailable from error
        if not recipient:
            raise MissingRecipient

        message = EmailMessage()
        message["From"] = "pet-sitting@petsitting.local"
        message["To"] = recipient
        message["Subject"] = _SUBJECTS[event.kind]
        message["Message-ID"] = f"<{event.id}@petsitting.local>"
        label = "Профиль" if event.kind in _VERIFICATION else "Бронь"
        message.set_content(f"{_SUBJECTS[event.kind]}. {label} {event.subject_id}.")
        try:
            # Close the socket after send_message returns. A failed QUIT after a
            # successful DATA reply must not cause another attempt to send.
            smtp = smtplib.SMTP(self._host, self._port, timeout=3)
            try:
                smtp.send_message(message)
            finally:
                smtp.close()
        except smtplib.SMTPRecipientsRefused as error:
            if any(400 <= code < 500 for code, _ in error.recipients.values()):
                raise MailUnavailable from error
            raise MailRejected from error
        except smtplib.SMTPResponseException as error:
            if 400 <= error.smtp_code < 500:
                raise MailUnavailable from error
            raise MailRejected from error
        except OSError as error:
            raise MailUnavailable from error
