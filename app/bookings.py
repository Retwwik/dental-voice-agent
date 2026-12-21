import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import Select, and_, case, func, or_, select, update
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.errors import Conflict, NotFound
from app.fields import LanguageCode, ShortText
from app.models import E164_PATTERN, Booking, Clinic, Slot
from app.slots import CLEARED_HOLD, SlotOut, is_open, require_slot
from app.tenancy import (
    AgentClinicDep,
    ClinicDep,
    day_after,
    get_doctor,
    local_midnight,
    local_period,
)

router = APIRouter(prefix="/clinics/{clinic_id}", tags=["bookings"])

HOLD_DURATION = timedelta(minutes=2)


class HoldRequest(BaseModel):
    call_id: ShortText


class HoldOut(BaseModel):
    slot: SlotOut
    hold_token: uuid.UUID
    hold_expires_at: datetime


class BookingCreate(BaseModel):
    """Contact details only. Never add health data here."""

    slot_id: uuid.UUID
    hold_token: uuid.UUID | None = None
    patient_name: ShortText
    patient_phone: Annotated[
        str,
        StringConstraints(pattern=E164_PATTERN),
    ]
    language: LanguageCode = "en"


class BookingOut(BaseModel):
    """The times when it was booked, in the clinic's timezone.

    slot_id is null if the booking was cancelled and its slot has since been removed.
    """

    booking_id: uuid.UUID
    clinic_id: uuid.UUID
    doctor_id: uuid.UUID
    slot_id: uuid.UUID | None
    start_ts: datetime
    end_ts: datetime
    patient_name: str
    patient_phone: str
    status: str
    language: str
    created_at: datetime

    @classmethod
    def build(cls, booking: Booking, clinic: Clinic) -> Self:
        zone = ZoneInfo(clinic.timezone)
        return cls(
            booking_id=booking.booking_id,
            clinic_id=booking.clinic_id,
            doctor_id=booking.doctor_id,
            slot_id=booking.slot_id,
            start_ts=booking.start_ts.astimezone(zone),
            end_ts=booking.end_ts.astimezone(zone),
            patient_name=booking.patient_name,
            patient_phone=booking.patient_phone,
            status=booking.status,
            language=booking.language,
            created_at=booking.created_at.astimezone(zone),
        )


def select_bookings(clinic_id: uuid.UUID) -> Select[tuple[Booking]]:
    return (
        select(Booking)
        .where(Booking.clinic_id == clinic_id)
        .order_by(Booking.start_ts, Booking.created_at)
    )


def list_doctor_bookings(
    session: Session,
    clinic: Clinic,
    doctor_id: uuid.UUID,
    from_date: date | None = None,
    to_date: date | None = None,
    status: str | None = None,
) -> list[Booking]:
    """Dates are inclusive and in the clinic's timezone."""
    get_doctor(session, clinic.id, doctor_id)
    query = select_bookings(clinic.id).where(Booking.doctor_id == doctor_id)
    if from_date is not None:
        query = query.where(Booking.start_ts >= local_midnight(clinic, from_date))
    if to_date is not None:
        query = query.where(Booking.start_ts < local_midnight(clinic, day_after(to_date)))
    if status is not None:
        query = query.where(Booking.status == status)
    return list(session.scalars(query))


def list_clinic_bookings(
    session: Session,
    clinic: Clinic,
    from_date: date,
    to_date: date,
    doctor_id: uuid.UUID | None = None,
    status: str | None = None,
) -> list[Booking]:
    """Every doctor's bookings, or one's. Dates are inclusive and in the clinic's timezone."""
    start, end = local_period(clinic, from_date, to_date)
    query = select_bookings(clinic.id).where(Booking.start_ts >= start, Booking.start_ts < end)
    if doctor_id is not None:
        get_doctor(session, clinic.id, doctor_id)
        query = query.where(Booking.doctor_id == doctor_id)
    if status is not None:
        query = query.where(Booking.status == status)
    return list(session.scalars(query))


def hold_slot(session: Session, clinic_id: uuid.UUID, slot_id: uuid.UUID, call_id: str) -> Slot:
    """Hold a slot for a call, releasing any other slot the call holds.

    Holding the same slot again returns the live hold unchanged, so a call cannot extend it.
    On conflict the caller must roll back, which keeps the call's previous hold.
    """
    # One hold change at a time per call; the partial unique index is the backstop.
    lock_key = func.hashtextextended(f"{clinic_id}:{call_id}", 0)
    session.execute(select(func.pg_advisory_xact_lock(lock_key)))

    held_by_call = and_(Slot.status == "held", Slot.held_by_call_id == call_id)
    # Lock in id order, so two calls moving to each other's slots cannot deadlock.
    locked = session.scalars(
        select(Slot)
        .where(Slot.clinic_id == clinic_id, or_(Slot.id == slot_id, held_by_call))
        .order_by(Slot.id)
        .with_for_update()
    ).all()
    if all(slot.id != slot_id for slot in locked):
        raise NotFound("slot not found")

    this_slot = and_(Slot.clinic_id == clinic_id, Slot.id == slot_id)
    existing = session.scalar(
        select(Slot).where(this_slot, held_by_call, Slot.hold_expires_at > func.now())
    )
    if existing is not None:
        return existing

    session.execute(
        update(Slot)
        .where(Slot.clinic_id == clinic_id, Slot.id != slot_id, held_by_call)
        .values(status="available", **CLEARED_HOLD)
        .execution_options(synchronize_session=False)
    )
    slot = session.scalar(
        update(Slot)
        .where(this_slot, Slot.start_ts > func.now(), is_open())
        .values(
            status="held",
            hold_token=uuid.uuid4(),
            hold_expires_at=func.now() + HOLD_DURATION,
            held_by_call_id=call_id,
        )
        .returning(Slot)
        .execution_options(synchronize_session=False, populate_existing=True)
    )
    if slot is None:
        raise Conflict("slot is not available")
    return slot


def confirm_booking(
    session: Session, clinic_id: uuid.UUID, details: BookingCreate
) -> tuple[Booking, bool]:
    """Book a slot atomically. The flag is False when a retry found the original booking.

    A retry for a different patient is a conflict, so nobody is told a booking is theirs when it
    is not.
    """
    can_book = is_open()
    if details.hold_token is not None:
        can_book = or_(can_book, and_(Slot.status == "held", Slot.hold_token == details.hold_token))
    slot = session.scalar(
        update(Slot)
        .where(
            Slot.clinic_id == clinic_id,
            Slot.id == details.slot_id,
            Slot.start_ts > func.now(),
            can_book,
        )
        .values(status="booked", **CLEARED_HOLD | {"hold_token": details.hold_token})
        .returning(Slot)
        .execution_options(synchronize_session=False)
    )
    if slot is None:
        if details.hold_token is not None:
            original = session.scalar(
                select_bookings(clinic_id)
                .join(Slot, and_(Slot.id == Booking.slot_id, Slot.clinic_id == Booking.clinic_id))
                .where(
                    Slot.id == details.slot_id,
                    Slot.status == "booked",
                    Slot.hold_token == details.hold_token,
                    Booking.status == "confirmed",
                )
            )
            if original is not None:
                if (original.patient_name, original.patient_phone) != (
                    details.patient_name,
                    details.patient_phone,
                ):
                    raise Conflict(
                        "hold_token was already used for a booking with a different"
                        " patient_name or patient_phone"
                    )
                return original, False
        require_slot(session, clinic_id, details.slot_id)
        raise Conflict("slot is not available")

    booking = Booking(
        clinic_id=clinic_id,
        doctor_id=slot.doctor_id,
        slot_id=slot.id,
        start_ts=slot.start_ts,
        end_ts=slot.end_ts,
        patient_name=details.patient_name,
        patient_phone=details.patient_phone,
        language=details.language,
    )
    session.add(booking)
    session.flush()
    return booking, True


def cancel_booking(session: Session, clinic_id: uuid.UUID, booking_id: uuid.UUID) -> Booking:
    """Cancel and reopen the slot, or block it if its day was blocked. Safe to repeat."""
    slot_id = session.scalar(
        update(Booking)
        .where(
            Booking.clinic_id == clinic_id,
            Booking.booking_id == booking_id,
            Booking.status == "confirmed",
        )
        .values(status="cancelled")
        .returning(Booking.slot_id)
        .execution_options(synchronize_session=False)
    )
    if slot_id is not None:
        session.execute(
            update(Slot)
            .where(Slot.clinic_id == clinic_id, Slot.id == slot_id)
            .values(
                status=case((Slot.block_on_cancel, "blocked"), else_="available"),
                # Unblocking the day later then reopens this slot too.
                day_block=case((Slot.block_on_cancel, "closed"), else_=None),
                block_on_cancel=False,
                **CLEARED_HOLD,
            )
            .execution_options(synchronize_session=False)
        )
    booking = session.scalar(select_bookings(clinic_id).where(Booking.booking_id == booking_id))
    if booking is None:
        raise NotFound("booking not found")
    return booking


@router.post("/slots/{slot_id}/hold")
def hold_slot_route(
    slot_id: uuid.UUID, body: HoldRequest, clinic: AgentClinicDep, session: SessionDep
) -> HoldOut:
    slot = hold_slot(session, clinic.id, slot_id, body.call_id)
    session.commit()
    return HoldOut(
        slot=SlotOut.build(slot, clinic),
        hold_token=slot.hold_token,
        hold_expires_at=slot.hold_expires_at.astimezone(ZoneInfo(clinic.timezone)),
    )


@router.post(
    "/bookings",
    status_code=201,
    responses={200: {"model": BookingOut, "description": "Already confirmed with this token"}},
)
def confirm_booking_route(
    body: BookingCreate, clinic: AgentClinicDep, session: SessionDep, response: Response
) -> BookingOut:
    booking, created = confirm_booking(session, clinic.id, body)
    session.commit()
    if not created:
        response.status_code = 200
    return BookingOut.build(booking, clinic)


@router.get("/bookings")
def list_clinic_bookings_route(
    clinic: ClinicDep,
    session: SessionDep,
    from_date: date,
    to_date: date,
    doctor_id: uuid.UUID | None = None,
    status: Literal["confirmed", "cancelled"] | None = None,
) -> list[BookingOut]:
    """The whole clinic's bookings, for up to 31 days."""
    bookings = list_clinic_bookings(session, clinic, from_date, to_date, doctor_id, status)
    return [BookingOut.build(booking, clinic) for booking in bookings]


@router.post("/bookings/{booking_id}/cancel")
def cancel_booking_route(
    booking_id: uuid.UUID, clinic: AgentClinicDep, session: SessionDep
) -> BookingOut:
    booking = cancel_booking(session, clinic.id, booking_id)
    session.commit()
    return BookingOut.build(booking, clinic)


@router.get("/doctors/{doctor_id}/bookings")
def list_doctor_bookings_route(
    doctor_id: uuid.UUID,
    clinic: ClinicDep,
    session: SessionDep,
    from_date: date | None = None,
    to_date: date | None = None,
    status: Literal["confirmed", "cancelled"] | None = None,
) -> list[BookingOut]:
    bookings = list_doctor_bookings(session, clinic, doctor_id, from_date, to_date, status)
    return [BookingOut.build(booking, clinic) for booking in bookings]
