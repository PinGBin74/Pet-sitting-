"""Pet cards, public host profiles, and moderator-only verification."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from booking.api.auth import CurrentUser, current_user, optional_current_user
from booking.domain.booking import StayPeriod, has_free_capacity
from booking.storage import BookingRow, HostRow, PetRow, get_session

router = APIRouter(tags=["Catalog"])
Database = Annotated[Session, Depends(get_session)]
Authenticated = Annotated[CurrentUser, Depends(current_user)]
OptionalUser = Annotated[CurrentUser | None, Depends(optional_current_user)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PetCreate(RequestModel):
    species: Literal["cat", "dog"]
    breed: str = Field(min_length=1, max_length=100)
    weight_kg: Decimal = Field(gt=0, max_digits=8, decimal_places=3)
    vaccinated_on: date | None = None
    notes: str = Field(default="", max_length=4000)

    @field_validator("vaccinated_on")
    @classmethod
    def no_future_vaccination(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("Vaccination date must not be in the future")
        return value


class PetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    species: Literal["cat", "dog"]
    breed: str
    weight_kg: Decimal
    vaccinated_on: date | None
    notes: str

    @field_validator("notes", mode="before")
    @classmethod
    def legacy_empty_notes(cls, value: str | None) -> str:
        return value or ""


class PetPage(BaseModel):
    items: list[PetResponse]
    limit: int
    offset: int


class HostCreate(RequestModel):
    district: str = Field(min_length=1, max_length=100)
    price_per_night: int = Field(gt=0, le=2_147_483_647)
    capacity: int = Field(ge=1, le=2_147_483_647)


class HostResponse(BaseModel):
    """A public representation with no contact or account credentials."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    district: str
    price_per_night: int
    capacity: int
    status: Literal["pending", "approved", "rejected"]
    rejection_reason: str | None = None


class HostPage(BaseModel):
    items: list[HostResponse]
    limit: int
    offset: int


class HostDecision(RequestModel):
    result: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def rejection_has_reason(self) -> "HostDecision":
        if self.result == "rejected" and not self.reason:
            raise ValueError("A rejection reason is required")
        return self


def require_moderator(user: CurrentUser) -> None:
    if user.role != "moderator":
        raise HTTPException(403, "Moderator role required")


@router.post("/v1/pets", status_code=201, response_model=PetResponse)
def create_pet(
    body: PetCreate, response: Response, user: Authenticated, session: Database
) -> PetRow:
    pet = PetRow(id=str(uuid4()), owner_id=user.id, **body.model_dump())
    session.add(pet)
    session.commit()
    session.refresh(pet)
    response.headers["Location"] = f"/v1/pets/{pet.id}"
    return pet


@router.get("/v1/pets", response_model=PetPage)
def list_pets(
    user: Authenticated, session: Database, limit: Limit = 20, offset: Offset = 0
) -> PetPage:
    pets = session.scalars(
        select(PetRow)
        .where(PetRow.owner_id == user.id)
        .order_by(PetRow.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return PetPage(items=[PetResponse.model_validate(p) for p in pets], limit=limit, offset=offset)


@router.post("/v1/hosts", status_code=201, response_model=HostResponse)
def create_host(
    body: HostCreate, response: Response, user: Authenticated, session: Database
) -> HostRow:
    host = HostRow(id=str(uuid4()), user_id=user.id, status="pending", **body.model_dump())
    session.add(host)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Host profile already exists") from None
    session.refresh(host)
    response.headers["Location"] = f"/v1/hosts/{host.id}"
    return host


@router.get("/v1/hosts", response_model=HostPage)
def list_hosts(
    session: Database,
    district: str | None = None,
    check_in: date | None = None,
    check_out: date | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> HostPage:
    if (check_in is None) != (check_out is None):
        raise HTTPException(422, "Both check_in and check_out are required")
    period = None
    if check_in is not None and check_out is not None:
        if check_in < date.today() or check_out <= check_in:
            raise HTTPException(422, "Invalid stay dates")
        period = StayPeriod(check_in, check_out)
    query = select(HostRow).where(HostRow.status == "approved").order_by(HostRow.id)
    if district is not None:
        query = query.where(HostRow.district == district)
    hosts = session.scalars(query).all()
    if period is not None:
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
            if has_free_capacity(period, host.capacity, confirmed):
                available.append(host)
        hosts = available
    return HostPage(
        items=[HostResponse.model_validate(h) for h in hosts[offset : offset + limit]],
        limit=limit,
        offset=offset,
    )


@router.get("/v1/hosts/{host_id}", response_model=HostResponse)
def get_host(host_id: UUID, user: OptionalUser, session: Database) -> HostRow:
    host = session.get(HostRow, str(host_id))
    if host is None or (host.status != "approved" and (user is None or host.user_id != user.id)):
        raise HTTPException(404, "Host not found")
    return host


@router.get("/v1/host-verifications", response_model=HostPage)
def list_verifications(
    user: Authenticated,
    session: Database,
    status: Literal["pending", "approved", "rejected"] = "pending",
    limit: Limit = 20,
    offset: Offset = 0,
) -> HostPage:
    require_moderator(user)
    hosts = session.scalars(
        select(HostRow)
        .where(HostRow.status == status)
        .order_by(HostRow.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return HostPage(
        items=[HostResponse.model_validate(h) for h in hosts], limit=limit, offset=offset
    )


@router.post(
    "/v1/host-verifications/{host_id}/decision", status_code=201, response_model=HostResponse
)
def decide_verification(
    host_id: UUID, body: HostDecision, response: Response, user: Authenticated, session: Database
) -> HostRow:
    require_moderator(user)
    host = session.scalar(select(HostRow).where(HostRow.id == str(host_id)).with_for_update())
    if host is None:
        raise HTTPException(404, "Host not found")
    if host.status != "pending":
        raise HTTPException(409, "Verification already decided")
    host.status = body.result
    host.rejection_reason = body.reason if body.result == "rejected" else None
    session.commit()
    session.refresh(host)
    response.headers["Location"] = f"/v1/host-verifications/{host.id}/decision"
    return host
