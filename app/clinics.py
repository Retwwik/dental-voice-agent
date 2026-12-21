import uuid
from functools import cache
from typing import Annotated, Self
from zoneinfo import available_timezones

from fastapi import APIRouter
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.doctors import list_doctors
from app.errors import Conflict
from app.fields import LanguageCode, ShortText
from app.models import Clinic, Doctor, Slot
from app.tenancy import AgentClinicDep, OwnerClinicDep

router = APIRouter(prefix="/clinics/{clinic_id}", tags=["clinic"])

timezones = cache(available_timezones)


def check_timezone(name: str) -> str:
    if name not in timezones():
        raise ValueError("unknown timezone")
    return name


def check_unique(languages: list[str]) -> list[str]:
    if len(set(languages)) != len(languages):
        raise ValueError("languages must not repeat")
    return languages


class ClinicUpdate(BaseModel):
    """Omitted fields are unchanged."""

    name: ShortText | None = None
    agent_name: ShortText | None = None
    languages: (
        Annotated[
            list[LanguageCode], Field(min_length=1, max_length=10), AfterValidator(check_unique)
        ]
        | None
    ) = None
    timezone: Annotated[str, AfterValidator(check_timezone)] | None = None
    max_concurrent_calls: Annotated[int, Field(ge=1, le=100)] | None = None
    slot_window_weeks: Annotated[int, Field(ge=1, le=26)] | None = None


class DoctorName(BaseModel):
    id: uuid.UUID
    name: str


class ClinicOut(BaseModel):
    """Includes the doctors' names, which the voice agent has no other way to learn."""

    id: uuid.UUID
    name: str
    agent_name: str
    languages: list[str]
    timezone: str
    max_concurrent_calls: int
    slot_window_weeks: int
    doctors: list[DoctorName]

    @classmethod
    def build(cls, clinic: Clinic, doctors: list[Doctor]) -> Self:
        return cls(
            id=clinic.id,
            name=clinic.name,
            agent_name=clinic.agent_name,
            languages=clinic.languages,
            timezone=clinic.timezone,
            max_concurrent_calls=clinic.max_concurrent_calls,
            slot_window_weeks=clinic.slot_window_weeks,
            doctors=[DoctorName(id=doctor.id, name=doctor.name) for doctor in doctors],
        )


def update_clinic(session: Session, clinic: Clinic, changes: ClinicUpdate) -> None:
    """The timezone cannot change while there are slots to come.

    They would keep their instant but move in local time, and blocked days would no longer line up.
    """
    # FOR UPDATE conflicts with the foreign key check on new slots, so none slip in meanwhile.
    session.refresh(clinic, with_for_update=True)
    if changes.timezone is not None and changes.timezone != clinic.timezone:
        to_come = exists().where(Slot.clinic_id == clinic.id, Slot.end_ts > func.now())
        if session.scalar(select(to_come)):
            raise Conflict("timezone cannot change while the clinic has current or future slots")
    for field, value in changes.model_dump(exclude_none=True).items():
        setattr(clinic, field, value)
    session.flush()


@router.get("")
def get_clinic_route(clinic: AgentClinicDep, session: SessionDep) -> ClinicOut:
    return ClinicOut.build(clinic, list_doctors(session, clinic.id))


@router.patch("")
def update_clinic_route(
    body: ClinicUpdate, clinic: OwnerClinicDep, session: SessionDep
) -> ClinicOut:
    update_clinic(session, clinic, body)
    doctors = list_doctors(session, clinic.id)
    session.commit()
    return ClinicOut.build(clinic, doctors)
