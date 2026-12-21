"""Staff accounts, managed by the clinic's owner. Owners come from make create-owner."""

import uuid
from typing import Self

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import lock_user, revoke_all_tokens
from app.db import SessionDep
from app.errors import Conflict, NotFound, constraint_as_conflict
from app.fields import Email, NewPassword
from app.models import User
from app.security import hash_password
from app.tenancy import OwnerClinicDep, get_doctor

router = APIRouter(prefix="/clinics/{clinic_id}/users", tags=["users"])


class StaffCreate(BaseModel):
    email: Email
    password: NewPassword
    doctor_id: uuid.UUID | None = None


class StaffUpdate(BaseModel):
    """An inactive user cannot log in, and their current sessions end at once."""

    is_active: bool


class UserOut(BaseModel):
    id: uuid.UUID
    clinic_id: uuid.UUID
    email: str
    role: str
    doctor_id: uuid.UUID | None
    is_active: bool

    @classmethod
    def build(cls, user: User) -> Self:
        return cls(**{field: getattr(user, field) for field in cls.model_fields})


def list_users(session: Session, clinic_id: uuid.UUID) -> list[User]:
    return list(
        session.scalars(select(User).where(User.clinic_id == clinic_id).order_by(User.email))
    )


def create_staff(session: Session, clinic_id: uuid.UUID, details: StaffCreate) -> User:
    if details.doctor_id is not None:
        get_doctor(session, clinic_id, details.doctor_id)
    user = User(
        clinic_id=clinic_id,
        email=details.email,
        password_hash=hash_password(details.password),
        role="staff",
        doctor_id=details.doctor_id,
    )
    session.add(user)
    with constraint_as_conflict("uq_users_email", "that email is already in use"):
        session.flush()
    return user


def set_staff_active(
    session: Session, clinic_id: uuid.UUID, user_id: uuid.UUID, is_active: bool
) -> User:
    user = _lock_staff(session, clinic_id, user_id)
    if user.is_active and not is_active:
        revoke_all_tokens(session, user)  # so that reactivating does not revive old sessions
    user.is_active = is_active
    session.flush()
    return user


def delete_staff(session: Session, clinic_id: uuid.UUID, user_id: uuid.UUID) -> None:
    session.delete(_lock_staff(session, clinic_id, user_id))
    session.flush()


def _lock_staff(session: Session, clinic_id: uuid.UUID, user_id: uuid.UUID) -> User:
    user = lock_user(session, clinic_id, user_id)
    if user is None:
        raise NotFound("user not found")
    if user.role != "staff":
        raise Conflict("owners cannot be changed here")
    return user


@router.get("")
def list_users_route(clinic: OwnerClinicDep, session: SessionDep) -> list[UserOut]:
    return [UserOut.build(user) for user in list_users(session, clinic.id)]


@router.post("", status_code=201)
def create_staff_route(body: StaffCreate, clinic: OwnerClinicDep, session: SessionDep) -> UserOut:
    user = create_staff(session, clinic.id, body)
    session.commit()
    return UserOut.build(user)


@router.patch("/{user_id}")
def update_staff_route(
    user_id: uuid.UUID, body: StaffUpdate, clinic: OwnerClinicDep, session: SessionDep
) -> UserOut:
    user = set_staff_active(session, clinic.id, user_id, body.is_active)
    session.commit()
    return UserOut.build(user)


@router.delete("/{user_id}", status_code=204)
def delete_staff_route(user_id: uuid.UUID, clinic: OwnerClinicDep, session: SessionDep) -> None:
    """Their sessions end at once."""
    delete_staff(session, clinic.id, user_id)
    session.commit()
