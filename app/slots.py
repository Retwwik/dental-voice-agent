import uuid
from datetime import UTC, date, datetime
from typing import Literal, Self
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, model_validator
from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.errors import Conflict, Invalid, NotFound, overlap_as_conflict
from app.models import Booking, Clinic, Slot
from app.tenancy import (
    AgentClinicDep,
    ClinicDep,
    day_after,
    get_doctor,
    local_midnight,
    local_period,
    lock_doctor,
)

router = APIRouter(prefix="/clinics/{clinic_id}", tags=["slots"])

CLEARED_HOLD = {"hold_token": None, "hold_expires_at": None, "held_by_call_id": None}


class SlotCreate(BaseModel):
    start_ts: AwareDatetime
    end_ts: AwareDatetime

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.end_ts <= self.start_ts:
            raise ValueError("end_ts must be after start_ts")
        return self


class SlotUpdate(BaseModel):
    """Omitted fields are unchanged. Set status to block or reopen a single slot."""

    start_ts: AwareDatetime | None = None
    end_ts: AwareDatetime | None = None
    status: Literal["available", "blocked"] | None = None


class SlotOut(BaseModel):
    """Times are in the clinic's timezone."""

    id: uuid.UUID
    clinic_id: uuid.UUID
    doctor_id: uuid.UUID
    start_ts: datetime
    end_ts: datetime
    status: str

    @classmethod
    def build(cls, slot: Slot, clinic: Clinic, status: str | None = None) -> Self:
        zone = ZoneInfo(clinic.timezone)
        return cls(
            id=slot.id,
            clinic_id=slot.clinic_id,
            doctor_id=slot.doctor_id,
            start_ts=slot.start_ts.astimezone(zone),
            end_ts=slot.end_ts.astimezone(zone),
            status=status or slot.status,
        )


class ScheduleOut(BaseModel):
    """A doctor's slots of every status, and the days closed by block-day."""

    slots: list[SlotOut]
    blocked_dates: list[date]


def is_open() -> ColumnElement[bool]:
    """Available, or held by a hold that has expired."""
    return or_(
        Slot.status == "available",
        and_(Slot.status == "held", Slot.hold_expires_at <= func.now()),
    )


def require_slot(session: Session, clinic_id: uuid.UUID, slot_id: uuid.UUID) -> Slot:
    slot = session.scalar(select(Slot).where(Slot.clinic_id == clinic_id, Slot.id == slot_id))
    if slot is None:
        raise NotFound("slot not found")
    return slot


def get_available_slots(
    session: Session,
    clinic: Clinic,
    doctor_id: uuid.UUID | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> list[Slot]:
    """Open slots that have not started. Dates are inclusive and in the clinic's timezone."""
    query = select(Slot).where(Slot.clinic_id == clinic.id, Slot.start_ts > func.now(), is_open())
    if doctor_id is not None:
        query = query.where(Slot.doctor_id == doctor_id)
    if from_date is not None:
        query = query.where(Slot.start_ts >= local_midnight(clinic, from_date))
    if to_date is not None:
        query = query.where(Slot.start_ts < local_midnight(clinic, day_after(to_date)))
    return list(session.scalars(query.order_by(Slot.start_ts, Slot.id)))


def get_schedule(
    session: Session, clinic: Clinic, doctor_id: uuid.UUID, from_date: date, to_date: date
) -> tuple[list[tuple[Slot, str]], list[date]]:
    """Slots that start in the range, each with its status now, and the blocked days.

    Blocking a day fills its gaps with "filler" slots. They only mark the day as blocked, so they
    are reported as a date and not as slots.
    """
    get_doctor(session, clinic.id, doctor_id)
    start, end = local_period(clinic, from_date, to_date)
    rows = session.execute(
        select(Slot, is_open())
        .where(
            Slot.clinic_id == clinic.id,
            Slot.doctor_id == doctor_id,
            Slot.start_ts >= start,
            Slot.start_ts < end,
        )
        .order_by(Slot.start_ts)
    ).all()
    zone = ZoneInfo(clinic.timezone)
    blocked = {slot.start_ts.astimezone(zone).date() for slot, _ in rows if is_filler(slot)}
    slots = [
        (slot, "available" if is_open_now else slot.status)
        for slot, is_open_now in rows
        if not is_filler(slot)
    ]
    return slots, sorted(blocked)


def is_filler(slot: Slot) -> bool:
    return slot.day_block == "filler"


def create_slot(
    session: Session, clinic_id: uuid.UUID, doctor_id: uuid.UUID, start: datetime, end: datetime
) -> Slot:
    _require_future(start)
    lock_doctor(session, clinic_id, doctor_id)
    slot = Slot(clinic_id=clinic_id, doctor_id=doctor_id, start_ts=start, end_ts=end)
    session.add(slot)
    with overlap_as_conflict():
        session.flush()
    return slot


def update_slot(
    session: Session, clinic_id: uuid.UUID, slot_id: uuid.UUID, changes: SlotUpdate
) -> Slot:
    slot = _lock_editable_slot(session, clinic_id, slot_id)
    if changes.model_dump(exclude_none=True):
        slot.day_block = None  # someone has decided about this slot, so unblock_day leaves it
    start = changes.start_ts or slot.start_ts
    end = changes.end_ts or slot.end_ts
    if end <= start:
        raise Invalid("end_ts must be after start_ts")
    if changes.start_ts is not None:
        _require_future(start)
    if (start, end) != (slot.start_ts, slot.end_ts):
        slot.from_rule = False  # now a custom slot, which changing a rule must not remove
    slot.start_ts, slot.end_ts = start, end
    if changes.status is not None:
        slot.status = changes.status
    elif slot.status == "held":  # only an expired hold gets this far
        slot.status = "available"
    for field, value in CLEARED_HOLD.items():
        setattr(slot, field, value)
    with overlap_as_conflict():
        session.flush()
    return slot


def delete_slot(session: Session, clinic_id: uuid.UUID, slot_id: uuid.UUID) -> None:
    slot = _lock_editable_slot(session, clinic_id, slot_id)
    has_history = exists().where(Booking.clinic_id == clinic_id, Booking.slot_id == slot_id)
    if session.scalar(select(has_history)):
        raise Conflict("slot has booking history; block it instead")
    session.delete(slot)
    session.flush()


def _lock_editable_slot(session: Session, clinic_id: uuid.UUID, slot_id: uuid.UUID) -> Slot:
    lock_doctor(session, clinic_id, require_slot(session, clinic_id, slot_id).doctor_id)
    slot = session.scalar(
        select(Slot)
        .where(
            Slot.clinic_id == clinic_id,
            Slot.id == slot_id,
            or_(is_open(), Slot.status == "blocked"),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if slot is None:
        raise Conflict("slot is held or booked")
    return slot


def _require_future(start: datetime) -> None:
    if start <= datetime.now(UTC):
        raise Invalid("start_ts must be in the future")


@router.get("/slots")
def list_available_slots_route(
    clinic: AgentClinicDep,
    session: SessionDep,
    doctor_id: uuid.UUID | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> list[SlotOut]:
    if doctor_id is not None:
        get_doctor(session, clinic.id, doctor_id)
    slots = get_available_slots(session, clinic, doctor_id, from_date, to_date)
    # An expired hold is still stored as "held", but callers can take it.
    return [SlotOut.build(slot, clinic, status="available") for slot in slots]


@router.get("/doctors/{doctor_id}/slots")
def get_schedule_route(
    doctor_id: uuid.UUID, clinic: ClinicDep, session: SessionDep, from_date: date, to_date: date
) -> ScheduleOut:
    """For the clinic's own calendar: past, held, booked and blocked slots too. Up to 31 days."""
    slots, blocked_dates = get_schedule(session, clinic, doctor_id, from_date, to_date)
    return ScheduleOut(
        slots=[SlotOut.build(slot, clinic, status) for slot, status in slots],
        blocked_dates=blocked_dates,
    )


@router.post("/doctors/{doctor_id}/slots", status_code=201)
def create_slot_route(
    doctor_id: uuid.UUID, body: SlotCreate, clinic: ClinicDep, session: SessionDep
) -> SlotOut:
    slot = create_slot(session, clinic.id, doctor_id, body.start_ts, body.end_ts)
    session.commit()
    return SlotOut.build(slot, clinic, status="available")


@router.patch("/slots/{slot_id}")
def update_slot_route(
    slot_id: uuid.UUID, body: SlotUpdate, clinic: ClinicDep, session: SessionDep
) -> SlotOut:
    slot = update_slot(session, clinic.id, slot_id, body)
    session.commit()
    return SlotOut.build(slot, clinic)


@router.delete("/slots/{slot_id}", status_code=204)
def delete_slot_route(slot_id: uuid.UUID, clinic: ClinicDep, session: SessionDep) -> None:
    delete_slot(session, clinic.id, slot_id)
    session.commit()
