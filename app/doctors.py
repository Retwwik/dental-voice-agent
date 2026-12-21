import uuid
from typing import Self

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.errors import Conflict
from app.fields import ShortText
from app.models import AvailabilityRule, Booking, Doctor, Slot, User
from app.tenancy import ClinicDep, OwnerClinicDep, get_doctor, lock_doctor

router = APIRouter(prefix="/clinics/{clinic_id}/doctors", tags=["doctors"])


class DoctorCreate(BaseModel):
    name: ShortText


class DoctorUpdate(BaseModel):
    """Omitted fields are unchanged."""

    name: ShortText | None = None


class DoctorOut(BaseModel):
    id: uuid.UUID
    clinic_id: uuid.UUID
    name: str

    @classmethod
    def build(cls, doctor: Doctor) -> Self:
        return cls(id=doctor.id, clinic_id=doctor.clinic_id, name=doctor.name)


def list_doctors(session: Session, clinic_id: uuid.UUID) -> list[Doctor]:
    query = select(Doctor).where(Doctor.clinic_id == clinic_id).order_by(Doctor.name, Doctor.id)
    return list(session.scalars(query))


def delete_doctor(session: Session, clinic_id: uuid.UUID, doctor_id: uuid.UUID) -> None:
    """Also deletes the doctor's rules and slots. Refused if there are any bookings or live holds.

    A user linked to the doctor keeps their login, without the link.
    """
    doctor = lock_doctor(session, clinic_id, doctor_id)
    of_doctor = (Slot.clinic_id == clinic_id, Slot.doctor_id == doctor_id)
    # A call that is booking one of these slots right now finishes first, and is then seen below.
    session.scalars(select(Slot.id).where(*of_doctor).order_by(Slot.id).with_for_update()).all()
    has_booking = exists().where(Booking.clinic_id == clinic_id, Booking.doctor_id == doctor_id)
    if session.scalar(select(has_booking)):
        raise Conflict("doctor has booking history")
    is_held = exists().where(
        *of_doctor, Slot.status == "held", Slot.hold_expires_at > func.clock_timestamp()
    )
    if session.scalar(select(is_held)):
        raise Conflict("a call is holding one of the doctor's slots")

    session.execute(delete(Slot).where(*of_doctor))
    session.execute(
        delete(AvailabilityRule).where(
            AvailabilityRule.clinic_id == clinic_id, AvailabilityRule.doctor_id == doctor_id
        )
    )
    session.execute(
        update(User)
        .where(User.clinic_id == clinic_id, User.doctor_id == doctor_id)
        .values(doctor_id=None)
    )
    session.delete(doctor)
    session.flush()


@router.get("")
def list_doctors_route(clinic: ClinicDep, session: SessionDep) -> list[DoctorOut]:
    return [DoctorOut.build(doctor) for doctor in list_doctors(session, clinic.id)]


@router.post("", status_code=201)
def create_doctor_route(
    body: DoctorCreate, clinic: OwnerClinicDep, session: SessionDep
) -> DoctorOut:
    doctor = Doctor(clinic_id=clinic.id, name=body.name)
    session.add(doctor)
    session.commit()
    return DoctorOut.build(doctor)


@router.get("/{doctor_id}")
def get_doctor_route(doctor_id: uuid.UUID, clinic: ClinicDep, session: SessionDep) -> DoctorOut:
    return DoctorOut.build(get_doctor(session, clinic.id, doctor_id))


@router.patch("/{doctor_id}")
def update_doctor_route(
    doctor_id: uuid.UUID, body: DoctorUpdate, clinic: OwnerClinicDep, session: SessionDep
) -> DoctorOut:
    doctor = get_doctor(session, clinic.id, doctor_id)
    if body.name is not None:
        doctor.name = body.name
    session.commit()
    return DoctorOut.build(doctor)


@router.delete("/{doctor_id}", status_code=204)
def delete_doctor_route(doctor_id: uuid.UUID, clinic: OwnerClinicDep, session: SessionDep) -> None:
    delete_doctor(session, clinic.id, doctor_id)
    session.commit()
