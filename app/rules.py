import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, NamedTuple, Self
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Uuid, any_, delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.errors import Invalid, NotFound
from app.models import AvailabilityRule, Booking, Clinic, Slot
from app.slots import is_open
from app.tenancy import ClinicDep, day_after, get_doctor, lock_doctor

router = APIRouter(prefix="/clinics/{clinic_id}/doctors/{doctor_id}", tags=["availability rules"])

MAX_DAYS = 92

Weekday = Annotated[int, Field(ge=0, le=6, description="0 = Monday")]
SlotMinutes = Annotated[int, Field(ge=5, le=480)]


class RuleCreate(BaseModel):
    """start_time and end_time are in the clinic's local time."""

    weekday: Weekday
    start_time: time
    end_time: time
    slot_minutes: SlotMinutes


class RuleUpdate(BaseModel):
    """Omitted fields are unchanged."""

    weekday: Weekday | None = None
    start_time: time | None = None
    end_time: time | None = None
    slot_minutes: SlotMinutes | None = None


class RuleOut(RuleCreate):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    clinic_id: uuid.UUID
    doctor_id: uuid.UUID


class GenerateRequest(BaseModel):
    """Both dates are inclusive and in the clinic's timezone."""

    from_date: date
    to_date: date

    @model_validator(mode="after")
    def check_range(self) -> Self:
        if not 0 <= (self.to_date - self.from_date).days < MAX_DAYS:
            raise ValueError(f"range must cover 1 to {MAX_DAYS} days")
        return self


class GenerateResult(BaseModel):
    created: int


class SlotChanges(NamedTuple):
    created: int
    removed: int


def require_rule(
    session: Session, clinic_id: uuid.UUID, doctor_id: uuid.UUID, rule_id: uuid.UUID
) -> AvailabilityRule:
    rule = session.scalar(
        select(AvailabilityRule).where(
            AvailabilityRule.clinic_id == clinic_id,
            AvailabilityRule.doctor_id == doctor_id,
            AvailabilityRule.id == rule_id,
        )
    )
    if rule is None:
        raise NotFound("rule not found")
    return rule


def list_rules(
    session: Session, clinic_id: uuid.UUID, doctor_id: uuid.UUID
) -> list[AvailabilityRule]:
    return list(
        session.scalars(
            select(AvailabilityRule)
            .where(AvailabilityRule.clinic_id == clinic_id, AvailabilityRule.doctor_id == doctor_id)
            .order_by(AvailabilityRule.weekday, AvailabilityRule.start_time, AvailabilityRule.id)
        )
    )


def check_times(rule: AvailabilityRule) -> None:
    if rule.start_time.tzinfo or rule.end_time.tzinfo:
        raise Invalid("rule times are clinic-local and must not carry an offset")
    if rule.end_time <= rule.start_time:
        raise Invalid("end_time must be after start_time")


def slot_times(
    rule: AvailabilityRule, day: date, zone: ZoneInfo
) -> list[tuple[datetime, datetime]]:
    """The whole slots that fit in the rule's window on `day`."""
    length = timedelta(minutes=rule.slot_minutes)
    local, closing = datetime.combine(day, rule.start_time), datetime.combine(day, rule.end_time)
    times = []
    while local + length <= closing:
        start = local.replace(tzinfo=zone).astimezone(UTC)
        times.append((start, start + length))
        local += length
    return times


def generate_slots(
    session: Session, clinic: Clinic, doctor_id: uuid.UUID, from_date: date, to_date: date
) -> int:
    """Create future slots from the weekly rules, skipping any time already taken by a slot."""
    lock_doctor(session, clinic.id, doctor_id)
    _lock_timezone(session, clinic)
    rules = list_rules(session, clinic.id, doctor_id)
    zone, now = ZoneInfo(clinic.timezone), datetime.now(UTC)
    days = [from_date + timedelta(days=n) for n in range((to_date - from_date).days + 1)]
    rows = [
        {
            "clinic_id": clinic.id,
            "doctor_id": doctor_id,
            "start_ts": start,
            "end_ts": end,
            "from_rule": True,
        }
        for day in days
        for rule in rules
        if rule.weekday == day.weekday()
        for start, end in slot_times(rule, day, zone)
        if start > now
    ]
    if not rows:
        return 0
    statement = insert(Slot).on_conflict_do_nothing().returning(Slot.id)
    return len(session.scalars(statement, rows).all())


def _lock_timezone(session: Session, clinic: Clinic) -> None:
    """Keep the timezone as it is until the transaction ends, and make sure it is current."""
    # FOR KEY SHARE: conflicts with update_clinic, but not with other bookings or schedules.
    session.refresh(clinic, with_for_update={"read": True, "key_share": True})


def _any_of(ids: Sequence[uuid.UUID]):
    """Like IN, but as one parameter: a dense schedule could pass the limit of 65,535."""
    return any_(literal(list(ids), ARRAY(Uuid)))


def remove_stale_slots(session: Session, clinic: Clinic, doctor_id: uuid.UUID) -> int:
    """Delete future open slots that came from a rule and no longer match any.

    Custom, booked, blocked and held slots stay. An expired hold counts as open, as it does
    everywhere else. The caller must have locked the doctor, so no slot moves meanwhile.
    """
    _lock_timezone(session, clinic)
    zone = ZoneInfo(clinic.timezone)
    removable = (
        Slot.clinic_id == clinic.id,
        Slot.doctor_id == doctor_id,
        Slot.from_rule,
        Slot.start_ts > func.now(),
        is_open(),
    )
    found = session.execute(select(Slot.id, Slot.start_ts, Slot.end_ts).where(*removable)).all()
    rules = list_rules(session, clinic.id, doctor_id)
    wanted = {
        times
        for day in {start.astimezone(zone).date() for _, start, _ in found}
        for rule in rules
        if rule.weekday == day.weekday()
        for times in slot_times(rule, day, zone)
    }
    stale = [slot_id for slot_id, start, end in found if (start, end) not in wanted]
    if not stale:
        return 0
    # Checked again under the lock: a call may have taken one of them since.
    locked = session.scalars(
        select(Slot.id)
        .where(*removable, Slot.id == _any_of(stale))
        .order_by(Slot.id)
        .with_for_update()
    ).all()
    # An open slot has no confirmed booking. Cancelled ones keep their own times.
    session.execute(
        update(Booking)
        .where(
            Booking.clinic_id == clinic.id,
            Booking.slot_id == _any_of(locked),
            Booking.status == "cancelled",
        )
        .values(slot_id=None)
        .execution_options(synchronize_session=False)
    )
    session.execute(
        delete(Slot)
        .where(Slot.clinic_id == clinic.id, Slot.id == _any_of(locked))
        .execution_options(synchronize_session=False)
    )
    return len(locked)


def _window(clinic: Clinic) -> tuple[date, date]:
    """Today, and the last day of the rolling window. Both are inclusive and clinic-local."""
    today = datetime.now(ZoneInfo(clinic.timezone)).date()
    return today, today + timedelta(weeks=clinic.slot_window_weeks, days=-1)


def regenerate_slots(session: Session, clinic: Clinic, doctor_id: uuid.UUID) -> SlotChanges:
    """Make the whole window match the rules. Call this after changing them."""
    doctor = lock_doctor(session, clinic.id, doctor_id)
    removed = remove_stale_slots(session, clinic, doctor_id)
    today, last = _window(clinic)
    created = generate_slots(session, clinic, doctor_id, today, last)
    doctor.slots_generated_to = last
    session.flush()
    return SlotChanges(created, removed)


def top_up_slots(session: Session, clinic: Clinic, doctor_id: uuid.UUID) -> SlotChanges:
    """Generate only the days that have entered the window since last time.

    Also removes stale slots that were held or booked when the rules changed and are now open.
    """
    doctor = lock_doctor(session, clinic.id, doctor_id)
    removed = remove_stale_slots(session, clinic, doctor_id)
    first, last = _window(clinic)
    if doctor.slots_generated_to is not None:
        first = max(first, day_after(doctor.slots_generated_to))
    if first > last:
        return SlotChanges(0, removed)
    created = generate_slots(session, clinic, doctor_id, first, last)
    doctor.slots_generated_to = last
    session.flush()
    return SlotChanges(created, removed)


@router.get("/rules")
def list_rules_route(doctor_id: uuid.UUID, clinic: ClinicDep, session: SessionDep) -> list[RuleOut]:
    get_doctor(session, clinic.id, doctor_id)
    return [RuleOut.model_validate(rule) for rule in list_rules(session, clinic.id, doctor_id)]


@router.post("/rules", status_code=201)
def create_rule_route(
    doctor_id: uuid.UUID, body: RuleCreate, clinic: ClinicDep, session: SessionDep
) -> RuleOut:
    """Also generates the doctor's slots for the clinic's rolling window."""
    lock_doctor(session, clinic.id, doctor_id)
    rule = AvailabilityRule(clinic_id=clinic.id, doctor_id=doctor_id, **body.model_dump())
    check_times(rule)
    session.add(rule)
    session.flush()
    regenerate_slots(session, clinic, doctor_id)
    session.commit()
    return RuleOut.model_validate(rule)


@router.patch("/rules/{rule_id}")
def update_rule_route(
    doctor_id: uuid.UUID,
    rule_id: uuid.UUID,
    body: RuleUpdate,
    clinic: ClinicDep,
    session: SessionDep,
) -> RuleOut:
    """Regenerates the doctor's slots. Custom, held, booked and blocked slots are not changed."""
    lock_doctor(session, clinic.id, doctor_id)
    rule = require_rule(session, clinic.id, doctor_id, rule_id)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(rule, field, value)
    check_times(rule)
    session.flush()
    regenerate_slots(session, clinic, doctor_id)
    session.commit()
    return RuleOut.model_validate(rule)


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule_route(
    doctor_id: uuid.UUID, rule_id: uuid.UUID, clinic: ClinicDep, session: SessionDep
) -> None:
    """Also removes its future open slots. Custom, held, booked and blocked slots stay."""
    lock_doctor(session, clinic.id, doctor_id)
    session.delete(require_rule(session, clinic.id, doctor_id, rule_id))
    session.flush()
    regenerate_slots(session, clinic, doctor_id)
    session.commit()


@router.post("/slots/generate")
def generate_slots_route(
    doctor_id: uuid.UUID, body: GenerateRequest, clinic: ClinicDep, session: SessionDep
) -> GenerateResult:
    created = generate_slots(session, clinic, doctor_id, body.from_date, body.to_date)
    session.commit()
    return GenerateResult(created=created)
