import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.bookings import BookingOut, select_bookings
from app.db import SessionDep
from app.errors import Invalid
from app.models import Booking, Clinic, Slot
from app.rules import generate_slots, remove_stale_slots
from app.slots import CLEARED_HOLD
from app.tenancy import ClinicDep, day_after, get_doctor, local_midnight, lock_doctor

router = APIRouter(prefix="/clinics/{clinic_id}/doctors/{doctor_id}", tags=["blocked days"])


class BlockDayRequest(BaseModel):
    """A date in the clinic's timezone."""

    date: date


class BlockDayResult(BaseModel):
    """Existing bookings are not cancelled; the clinic decides what to do with them."""

    blocked_slot_ids: list[uuid.UUID]
    existing_bookings: list[BookingOut]


class UnblockDayResult(BaseModel):
    """Bookings on the day are untouched. Slots that no longer match the rules are not reopened."""

    reopened_slot_ids: list[uuid.UUID]


def _lock_day(
    session: Session, clinic: Clinic, doctor_id: uuid.UUID, day: date
) -> tuple[list[Slot], datetime, datetime]:
    """Lock the doctor and every slot that touches the day. Also returns the day's bounds."""
    day_start = local_midnight(clinic, day)
    day_end = local_midnight(clinic, day_after(day))
    if day_end <= datetime.now(UTC):
        raise Invalid("date is in the past")

    lock_doctor(session, clinic.id, doctor_id)
    slots = list(
        session.scalars(
            select(Slot)
            .where(
                Slot.clinic_id == clinic.id,
                Slot.doctor_id == doctor_id,
                Slot.start_ts < day_end,
                Slot.end_ts > day_start,
            )
            .order_by(Slot.id)
            .with_for_update()
        )
    )
    slots.sort(key=lambda slot: slot.start_ts)
    return slots, day_start, day_end


def block_day(
    session: Session, clinic: Clinic, doctor_id: uuid.UUID, day: date
) -> tuple[list[Slot], list[Booking]]:
    """Block everything on `day` except booked slots.

    Gaps are filled with blocked slots. The no-overlap constraint then stops rules or
    custom slots from opening time on that day later.
    """
    slots, day_start, day_end = _lock_day(session, clinic, doctor_id, day)
    blocked, booked, cursor = [], [], day_start
    gaps = []
    for slot in slots:
        if slot.start_ts > cursor:
            gaps.append((cursor, slot.start_ts))
        cursor = slot.end_ts
        if slot.status == "booked":
            slot.block_on_cancel = True
            booked.append(slot.id)
        else:
            if slot.status != "blocked":
                slot.day_block = "closed"
            slot.status = "blocked"
            for field, value in CLEARED_HOLD.items():
                setattr(slot, field, value)
            blocked.append(slot)
    if cursor < day_end:
        gaps.append((cursor, day_end))
    fillers = [
        Slot(
            clinic_id=clinic.id,
            doctor_id=doctor_id,
            start_ts=start,
            end_ts=end,
            status="blocked",
            day_block="filler",
        )
        for start, end in gaps
    ]
    session.add_all(fillers)
    session.flush()

    query = select_bookings(clinic.id).where(
        Booking.slot_id.in_(booked), Booking.status == "confirmed"
    )
    return blocked + fillers, list(session.scalars(query))


def unblock_day(session: Session, clinic: Clinic, doctor_id: uuid.UUID, day: date) -> list[Slot]:
    """Undo block_day. Slots that were blocked one by one stay blocked.

    Booked slots only lose their block_on_cancel flag, so cancelling reopens them again. While a
    day is blocked, rule changes and the daily top-up pass it by, so it catches up with them here.
    """
    slots, _, _ = _lock_day(session, clinic, doctor_id, day)
    reopened = []
    for slot in slots:
        if slot.status == "booked":
            slot.block_on_cancel = False
        elif slot.day_block == "filler":
            session.delete(slot)  # never bookable, so it has no history
        elif slot.day_block == "closed":
            slot.status, slot.day_block = "available", None
            reopened.append(slot)
    session.flush()

    remove_stale_slots(session, clinic, doctor_id)
    generated_to = get_doctor(session, clinic.id, doctor_id).slots_generated_to
    if generated_to is not None and day <= generated_to:
        generate_slots(session, clinic, doctor_id, day, day)
    reopened_ids = [slot.id for slot in reopened]
    kept = set(
        session.scalars(
            select(Slot.id).where(Slot.clinic_id == clinic.id, Slot.id.in_(reopened_ids))
        )
    )
    return [slot for slot in reopened if slot.id in kept]


@router.post("/block-day")
def block_day_route(
    doctor_id: uuid.UUID, body: BlockDayRequest, clinic: ClinicDep, session: SessionDep
) -> BlockDayResult:
    blocked, bookings = block_day(session, clinic, doctor_id, body.date)
    session.commit()
    return BlockDayResult(
        blocked_slot_ids=[slot.id for slot in blocked],
        existing_bookings=[BookingOut.build(booking, clinic) for booking in bookings],
    )


@router.post("/unblock-day")
def unblock_day_route(
    doctor_id: uuid.UUID, body: BlockDayRequest, clinic: ClinicDep, session: SessionDep
) -> UnblockDayResult:
    reopened = unblock_day(session, clinic, doctor_id, body.date)
    session.commit()
    return UnblockDayResult(reopened_slot_ids=[slot.id for slot in reopened])
