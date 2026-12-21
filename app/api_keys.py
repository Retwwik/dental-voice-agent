"""Keys for voice agents, managed by the clinic's owner."""

import uuid
from datetime import datetime
from typing import Self

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.errors import NotFound
from app.fields import ShortText
from app.models import ApiKey
from app.security import API_KEY_PREFIX, digest, new_secret
from app.tenancy import OwnerClinicDep

router = APIRouter(prefix="/clinics/{clinic_id}/api-keys", tags=["API keys"])


class ApiKeyCreate(BaseModel):
    name: ShortText


class ApiKeyOut(BaseModel):
    id: uuid.UUID
    clinic_id: uuid.UUID
    name: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None

    @classmethod
    def build(cls, row: ApiKey, **extra: str) -> Self:
        return cls(**{field: getattr(row, field) for field in ApiKeyOut.model_fields}, **extra)


class ApiKeyCreated(ApiKeyOut):
    """The only time the key itself is shown."""

    key: str


def list_api_keys(session: Session, clinic_id: uuid.UUID) -> list[ApiKey]:
    query = select(ApiKey).where(ApiKey.clinic_id == clinic_id)
    return list(session.scalars(query.order_by(ApiKey.created_at, ApiKey.id)))


def create_api_key(session: Session, clinic_id: uuid.UUID, name: str) -> tuple[ApiKey, str]:
    secret = new_secret(API_KEY_PREFIX)
    key = ApiKey(clinic_id=clinic_id, name=name, key_hash=digest(secret))
    session.add(key)
    session.flush()
    return key, secret


def revoke_api_key(session: Session, clinic_id: uuid.UUID, key_id: uuid.UUID) -> ApiKey:
    """Safe to repeat; the first time is kept."""
    key = session.scalar(
        select(ApiKey).where(ApiKey.clinic_id == clinic_id, ApiKey.id == key_id).with_for_update()
    )
    if key is None:
        raise NotFound("API key not found")
    if key.revoked_at is None:
        key.revoked_at = session.scalar(select(func.now()))
        session.flush()
    return key


@router.get("")
def list_api_keys_route(clinic: OwnerClinicDep, session: SessionDep) -> list[ApiKeyOut]:
    return [ApiKeyOut.build(key) for key in list_api_keys(session, clinic.id)]


@router.post("", status_code=201)
def create_api_key_route(
    body: ApiKeyCreate, clinic: OwnerClinicDep, session: SessionDep, response: Response
) -> ApiKeyCreated:
    key, secret = create_api_key(session, clinic.id, body.name)
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    return ApiKeyCreated.build(key, key=secret)


@router.post("/{key_id}/revoke")
def revoke_api_key_route(
    key_id: uuid.UUID, clinic: OwnerClinicDep, session: SessionDep
) -> ApiKeyOut:
    key = revoke_api_key(session, clinic.id, key_id)
    session.commit()
    return ApiKeyOut.build(key)
