import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Self
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.errors import Invalid, NotFound
from app.models import AvailabilityRule, Clinic, Slot
from app.tenancy import ClinicDep, get_doctor, lock_doctor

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
    rules = list_rules(session, clinic.id, doctor_id)
    zone, now = ZoneInfo(clinic.timezone), datetime.now(UTC)
    days = [from_date + timedelta(days=n) for n in range((to_date - from_date).days + 1)]
    rows = [
        {"clinic_id": clinic.id, "doctor_id": doctor_id, "start_ts": start, "end_ts": end}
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


@router.get("/rules")
def list_rules_route(doctor_id: uuid.UUID, clinic: ClinicDep, session: SessionDep) -> list[RuleOut]:
    get_doctor(session, clinic.id, doctor_id)
    return [RuleOut.model_validate(rule) for rule in list_rules(session, clinic.id, doctor_id)]


@router.post("/rules", status_code=201)
def create_rule_route(
    doctor_id: uuid.UUID, body: RuleCreate, clinic: ClinicDep, session: SessionDep
) -> RuleOut:
    get_doctor(session, clinic.id, doctor_id)
    rule = AvailabilityRule(clinic_id=clinic.id, doctor_id=doctor_id, **body.model_dump())
    check_times(rule)
    session.add(rule)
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
    """Existing slots are not changed."""
    rule = require_rule(session, clinic.id, doctor_id, rule_id)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(rule, field, value)
    check_times(rule)
    session.commit()
    return RuleOut.model_validate(rule)


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule_route(
    doctor_id: uuid.UUID, rule_id: uuid.UUID, clinic: ClinicDep, session: SessionDep
) -> None:
    """Existing slots are not changed."""
    session.delete(require_rule(session, clinic.id, doctor_id, rule_id))
    session.commit()


@router.post("/slots/generate")
def generate_slots_route(
    doctor_id: uuid.UUID, body: GenerateRequest, clinic: ClinicDep, session: SessionDep
) -> GenerateResult:
    created = generate_slots(session, clinic, doctor_id, body.from_date, body.to_date)
    session.commit()
    return GenerateResult(created=created)
