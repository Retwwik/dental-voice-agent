import uuid
from datetime import date, datetime
from typing import Literal, Self
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import Select, and_, select
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.models import Booking, Clinic, Slot
from app.tenancy import ClinicDep, day_after, get_doctor, local_midnight

router = APIRouter(prefix="/clinics/{clinic_id}", tags=["bookings"])


class BookingOut(BaseModel):
    """Slot times are in the clinic's timezone."""

    booking_id: uuid.UUID
    clinic_id: uuid.UUID
    doctor_id: uuid.UUID
    slot_id: uuid.UUID
    start_ts: datetime
    end_ts: datetime
    patient_name: str
    patient_phone: str
    status: str
    language: str
    created_at: datetime

    @classmethod
    def build(cls, booking: Booking, slot: Slot, clinic: Clinic) -> Self:
        zone = ZoneInfo(clinic.timezone)
        return cls(
            booking_id=booking.booking_id,
            clinic_id=booking.clinic_id,
            doctor_id=booking.doctor_id,
            slot_id=booking.slot_id,
            start_ts=slot.start_ts.astimezone(zone),
            end_ts=slot.end_ts.astimezone(zone),
            patient_name=booking.patient_name,
            patient_phone=booking.patient_phone,
            status=booking.status,
            language=booking.language,
            created_at=booking.created_at.astimezone(zone),
        )


def bookings_with_slots(clinic_id: uuid.UUID) -> Select[tuple[Booking, Slot]]:
    return (
        select(Booking, Slot)
        .join(Slot, and_(Slot.id == Booking.slot_id, Slot.clinic_id == Booking.clinic_id))
        .where(Booking.clinic_id == clinic_id)
        .order_by(Slot.start_ts, Booking.created_at)
    )


def list_doctor_bookings(
    session: Session,
    clinic: Clinic,
    doctor_id: uuid.UUID,
    from_date: date | None = None,
    to_date: date | None = None,
    status: str | None = None,
) -> list[tuple[Booking, Slot]]:
    """Dates are inclusive and in the clinic's timezone."""
    get_doctor(session, clinic.id, doctor_id)
    query = bookings_with_slots(clinic.id).where(Booking.doctor_id == doctor_id)
    if from_date is not None:
        query = query.where(Slot.start_ts >= local_midnight(clinic, from_date))
    if to_date is not None:
        query = query.where(Slot.start_ts < local_midnight(clinic, day_after(to_date)))
    if status is not None:
        query = query.where(Booking.status == status)
    return [(booking, slot) for booking, slot in session.execute(query)]


@router.get("/doctors/{doctor_id}/bookings")
def list_doctor_bookings_route(
    doctor_id: uuid.UUID,
    clinic: ClinicDep,
    session: SessionDep,
    from_date: date | None = None,
    to_date: date | None = None,
    status: Literal["confirmed", "cancelled"] | None = None,
) -> list[BookingOut]:
    rows = list_doctor_bookings(session, clinic, doctor_id, from_date, to_date, status)
    return [BookingOut.build(booking, slot, clinic) for booking, slot in rows]
