"""Pet cards, public host profiles, and moderator-only verification."""

import re
from contextlib import suppress
from datetime import UTC, date, datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from booking.api.auth import CurrentUser, current_user, optional_current_user
from booking.api.dependencies import get_event_bus, get_hosts_cache, publish_committed
from booking.api.pagination import decode_cursor, next_cursor
from booking.api.problems import ProblemError
from booking.config import Settings, get_settings
from booking.domain.booking import StayPeriod, free_places
from booking.ports.cache import Cache, CacheUnavailable
from booking.ports.event_bus import Event, EventBus, EventKind
from booking.storage import BookingRow, HostRow, PetRow, UserRow, get_session

router = APIRouter(tags=["Catalog"])
Database = Annotated[Session, Depends(get_session)]
Authenticated = Annotated[CurrentUser, Depends(current_user)]
OptionalUser = Annotated[CurrentUser | None, Depends(optional_current_user)]
Limit = Annotated[int, Query(ge=1, le=100)]


def date_text(value: object) -> str:
    if not isinstance(value, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None:
        raise ValueError("An ISO date string is required")
    return value


DateInput = Annotated[date, BeforeValidator(date_text)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PetCreate(RequestModel):
    species: Literal["cat", "dog"]
    breed: str = Field(min_length=1, max_length=100)
    weight_kg: float = Field(gt=0, le=120, allow_inf_nan=False, strict=True)
    vaccinated_on: DateInput
    notes: str = Field(default="", max_length=2000)

    @field_validator("vaccinated_on")
    @classmethod
    def no_future_vaccination(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("Vaccination date must not be in the future")
        return value


class PetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    species: Literal["cat", "dog"]
    breed: str
    weight_kg: float
    vaccinated_on: date
    notes: str

    @field_validator("notes", mode="before")
    @classmethod
    def legacy_empty_notes(cls, value: str | None) -> str:
        return value or ""


class PetPage(BaseModel):
    items: list[PetResponse]
    next_cursor: str | None


class HostCreate(RequestModel):
    district: str = Field(min_length=1)
    price_per_night: int = Field(gt=0, strict=True)
    capacity: int = Field(ge=1, le=10, strict=True)
    about: str = Field(default="", max_length=2000)


class HostView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    district: str
    price_per_night: int
    capacity: int
    about: str = ""
    photo_ids: list[str] = Field(default_factory=list)


class HostPublic(HostView):
    """Public profile without moderation details, contacts or account credentials."""

    rating: float | None = None
    reviews_count: int = 0
    # The name the host registered with; not a contact (NFR-02). Added for the
    # client (ЛР 8): a notice signed by nobody is not one people trust.
    display_name: str


class HostSearchItem(HostPublic):
    """A search result: places free on every night of the requested stay."""

    free_places: int


def public_host(host: HostRow, session: Session, **extra: object) -> dict[str, object]:
    owner = session.get(UserRow, host.user_id)
    assert owner is not None
    return HostView.model_validate(host).model_dump() | {"display_name": owner.display_name} | extra


class HostOwnView(HostView):
    status: Literal["pending", "approved", "rejected"]
    rejection_reason: str | None = None


class HostPage(BaseModel):
    items: list[HostSearchItem]
    next_cursor: str | None


class HostVerification(BaseModel):
    id: str
    host: HostOwnView
    submitted_at: datetime


class VerificationPage(BaseModel):
    items: list[HostVerification]
    next_cursor: str | None


class HostDecision(RequestModel):
    result: Literal["approved", "rejected"]
    reason: str = Field(default="", min_length=1, max_length=1000)

    @model_validator(mode="after")
    def rejection_has_reason(self) -> "HostDecision":
        if self.result == "rejected" and not self.reason:
            raise ValueError("A rejection reason is required")
        return self


class VerificationDecision(BaseModel):
    host_id: str
    result: Literal["approved", "rejected"]
    reason: str | None
    decided_at: datetime


def require_moderator(user: CurrentUser) -> None:
    if user.role != "moderator":
        raise HTTPException(403, "Moderator role required")


@router.post("/v1/pets", status_code=201, response_model=PetResponse, operation_id="createPet")
def create_pet(
    body: PetCreate, response: Response, user: Authenticated, session: Database
) -> PetRow:
    pet = PetRow(id=str(uuid4()), owner_id=user.id, **body.model_dump())
    session.add(pet)
    session.commit()
    session.refresh(pet)
    response.headers["Location"] = f"/v1/pets/{pet.id}"
    return pet


@router.get("/v1/pets", response_model=PetPage, operation_id="listPets")
def list_pets(
    user: Authenticated, session: Database, limit: Limit = 20, cursor: str | None = None
) -> PetPage:
    scope = f"pets:{user.id}"
    offset = decode_cursor(cursor, scope)
    rows = session.scalars(
        select(PetRow)
        .where(PetRow.owner_id == user.id)
        .order_by(PetRow.id)
        .limit(limit + 1)
        .offset(offset)
    ).all()
    items = [PetResponse.model_validate(p) for p in rows[:limit]]
    return PetPage(
        items=items,
        next_cursor=next_cursor(offset, len(items), len(rows) > limit, scope),
    )


@router.post(
    "/v1/hosts", status_code=201, response_model=HostOwnView, operation_id="createHostProfile"
)
def create_host(
    body: HostCreate, response: Response, user: Authenticated, session: Database
) -> HostRow:
    host = HostRow(id=str(uuid4()), user_id=user.id, status="pending", **body.model_dump())
    session.add(host)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ProblemError(409, "host-profile-exists", "Host profile already exists") from None
    session.refresh(host)
    response.headers["Location"] = f"/v1/hosts/{host.id}"
    return host


@router.get("/v1/hosts", response_model=HostPage, operation_id="searchHosts")
def list_hosts(
    session: Database,
    district: Annotated[str, Query(min_length=1)],
    check_in: DateInput,
    check_out: DateInput,
    cache: Annotated[Cache | None, Depends(get_hosts_cache)],
    settings: Annotated[Settings, Depends(get_settings)],
    limit: Limit = 20,
    cursor: str | None = None,
) -> HostPage:
    if check_in < date.today() or check_out <= check_in:
        raise HTTPException(422, "Invalid stay dates")
    period = StayPeriod(check_in, check_out)
    scope = f"hosts:{district}:{check_in}:{check_out}"
    offset = decode_cursor(cursor, scope)
    cache_key = None
    ttl = settings.hosts_cache_ttl_seconds
    if cache is not None and ttl:
        try:
            generation = cache.hosts_generation()
            page_id = sha256(f"{scope}:{offset}:{limit}".encode()).hexdigest()
            cache_key = f"booking:hosts:page:{generation}:{page_id}"
            if (cached := cache.get(cache_key)) is not None:
                return HostPage.model_validate_json(cached)
        except CacheUnavailable:
            cache_key = None
        except ValidationError:
            # Rebuild a page written by a different version of the API.
            pass
    hosts = session.scalars(
        select(HostRow)
        .where(HostRow.status == "approved", HostRow.district == district)
        .order_by(HostRow.id)
    ).all()
    available = []
    for host in hosts:
        bookings = session.scalars(
            select(BookingRow).where(
                BookingRow.host_id == host.id,
                BookingRow.status == "confirmed",
                BookingRow.check_in < period.check_out,
                BookingRow.check_out > period.check_in,
            )
        ).all()
        confirmed = [StayPeriod(b.check_in, b.check_out) for b in bookings]
        free = free_places(period, host.capacity, confirmed)
        if free > 0:
            available.append((host, free))
    page = available[offset : offset + limit + 1]
    items = [
        HostSearchItem.model_validate(public_host(host, session, free_places=free))
        for host, free in page[:limit]
    ]
    result = HostPage(
        items=items,
        next_cursor=next_cursor(offset, len(items), len(page) > limit, scope),
    )
    if cache is not None and cache_key is not None:
        with suppress(CacheUnavailable):
            cache.put(cache_key, result.model_dump_json(), ttl)
    return result


@router.get("/v1/hosts/{host_id}", response_model=HostPublic | HostOwnView, operation_id="getHost")
def get_host(host_id: UUID, user: OptionalUser, session: Database) -> HostPublic | HostOwnView:
    host = session.get(HostRow, str(host_id))
    if host is None or (host.status != "approved" and (user is None or host.user_id != user.id)):
        raise HTTPException(404, "Host not found")
    if user is not None and host.user_id == user.id:
        return HostOwnView.model_validate(host)
    return HostPublic.model_validate(public_host(host, session))


@router.get(
    "/v1/host-verifications", response_model=VerificationPage, operation_id="listHostVerifications"
)
def list_verifications(
    user: Authenticated,
    session: Database,
    status: Literal["pending"] = "pending",
    limit: Limit = 20,
    cursor: str | None = None,
) -> VerificationPage:
    require_moderator(user)
    scope = f"verifications:{user.id}:{status}"
    offset = decode_cursor(cursor, scope)
    rows = session.scalars(
        select(HostRow)
        .where(HostRow.status == status)
        .order_by(HostRow.created_at, HostRow.id)
        .limit(limit + 1)
        .offset(offset)
    ).all()
    items = [
        HostVerification(id=h.id, host=HostOwnView.model_validate(h), submitted_at=h.created_at)
        for h in rows[:limit]
    ]
    return VerificationPage(
        items=items,
        next_cursor=next_cursor(offset, len(items), len(rows) > limit, scope),
    )


@router.post(
    "/v1/host-verifications/{host_id}/decision",
    status_code=201,
    response_model=VerificationDecision,
    operation_id="decideHostVerification",
)
def decide_verification(
    host_id: UUID,
    body: HostDecision,
    response: Response,
    user: Authenticated,
    session: Database,
    bus: Annotated[EventBus, Depends(get_event_bus)],
) -> VerificationDecision:
    require_moderator(user)
    host = session.scalar(select(HostRow).where(HostRow.id == str(host_id)).with_for_update())
    if host is None:
        raise HTTPException(404, "Host not found")
    if host.status != "pending":
        raise ProblemError(409, "already-decided", "Verification already decided")
    host.status = body.result
    host.rejection_reason = body.reason if body.result == "rejected" else None
    host.decided_at = datetime.now(UTC)
    session.commit()
    kind = EventKind.HOST_APPROVED if body.result == "approved" else EventKind.HOST_REJECTED
    publish_committed(bus, Event(uuid4(), kind, host_id, host.decided_at))
    response.headers["Location"] = f"/v1/host-verifications/{host.id}/decision"
    return VerificationDecision(
        host_id=host.id,
        result=body.result,
        reason=host.rejection_reason,
        decided_at=host.decided_at,
    )
