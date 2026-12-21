"""Clinic-scoped lookups. Another clinic's rows look the same as missing ones."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.credentials import PrincipalDep
from app.db import SessionDep
from app.errors import Forbidden, Invalid, NotFound
from app.models import Clinic, Doctor

MAX_LISTED_DAYS = 31


class ClinicAccess:
    """Returns the clinic in the URL if the caller belongs to it and has one of the roles.

    Everything under /clinics/{clinic_id} must depend on one of the three below.
    """

    def __init__(self, *roles: str) -> None:
        self.roles = roles

    def __call__(
        self, clinic_id: uuid.UUID, principal: PrincipalDep, session: SessionDep
    ) -> Clinic:
        clinic = None
        if principal.clinic_id == clinic_id:
            clinic = session.get(Clinic, clinic_id)
        if clinic is None:
            raise NotFound("clinic not found")
        if principal.role not in self.roles:
            raise Forbidden("not allowed for this role")
        return clinic


# The plain name shuts agents out, so letting them in is always a deliberate choice.
ClinicDep = Annotated[Clinic, Depends(ClinicAccess("owner", "staff"))]
AgentClinicDep = Annotated[Clinic, Depends(ClinicAccess("owner", "staff", "agent"))]
OwnerClinicDep = Annotated[Clinic, Depends(ClinicAccess("owner"))]


def get_doctor(session: Session, clinic_id: uuid.UUID, doctor_id: uuid.UUID) -> Doctor:
    return _doctor(session, clinic_id, doctor_id, lock=False)


def lock_doctor(session: Session, clinic_id: uuid.UUID, doctor_id: uuid.UUID) -> Doctor:
    """Serialise changes to one doctor's schedule until the transaction ends."""
    return _doctor(session, clinic_id, doctor_id, lock=True)


def _doctor(session: Session, clinic_id: uuid.UUID, doctor_id: uuid.UUID, lock: bool) -> Doctor:
    query = select(Doctor).where(Doctor.clinic_id == clinic_id, Doctor.id == doctor_id)
    if lock:
        # FOR NO KEY UPDATE: foreign key checks on the doctor are not blocked.
        query = query.with_for_update(key_share=True)
    doctor = session.scalar(query)
    if doctor is None:
        raise NotFound("doctor not found")
    return doctor


def local_midnight(clinic: Clinic, day: date) -> datetime:
    """The UTC instant at which `day` starts in the clinic's timezone."""
    return datetime.combine(day, time.min, ZoneInfo(clinic.timezone)).astimezone(UTC)


def day_after(day: date) -> date:
    return day + timedelta(days=1)


def local_period(clinic: Clinic, from_date: date, to_date: date) -> tuple[datetime, datetime]:
    """When a range of clinic-local days starts and ends. Both dates are inclusive."""
    if not 0 <= (to_date - from_date).days < MAX_LISTED_DAYS:
        raise Invalid(f"range must cover 1 to {MAX_LISTED_DAYS} days")
    try:
        return local_midnight(clinic, from_date), local_midnight(clinic, day_after(to_date))
    except OverflowError as error:
        raise Invalid("date is out of range") from error
