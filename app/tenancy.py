"""Clinic-scoped lookups. Another clinic's rows look the same as missing ones."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionDep, use_clinic
from app.errors import NotFound
from app.models import Clinic, Doctor


def get_clinic(clinic_id: uuid.UUID, session: SessionDep) -> Clinic:
    use_clinic(session, clinic_id)
    clinic = session.get(Clinic, clinic_id)
    if clinic is None:
        raise NotFound("clinic not found")
    return clinic


ClinicDep = Annotated[Clinic, Depends(get_clinic)]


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
