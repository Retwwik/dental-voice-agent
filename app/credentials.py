"""Who is calling: a user with an access token, or a voice agent with an API key."""

import uuid
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.orm import Session

from app.db import SessionDep, use_clinic
from app.errors import Unauthorized
from app.models import ApiKey, User
from app.security import digest
from app.tokens import read_access_token

BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]
ApiKeyDep = Annotated[str | None, Depends(APIKeyHeader(name="X-API-Key", auto_error=False))]

INVALID = "invalid or expired credentials"


@dataclass(frozen=True)
class Principal:
    id: uuid.UUID
    clinic_id: uuid.UUID
    role: Literal["owner", "staff", "agent"]


def authenticate_user(session: Session, token: str) -> Principal:
    """Checked against the database each time, so logout-all and removal apply at once."""
    claims = read_access_token(token)
    use_clinic(session, claims.clinic_id)
    user = session.scalar(
        select(User).where(
            User.clinic_id == claims.clinic_id, User.id == claims.user_id, User.is_active
        )
    )
    if user is None:
        raise Unauthorized(INVALID)
    if user.tokens_revoked_at and claims.issued_at <= user.tokens_revoked_at.timestamp():
        raise Unauthorized(INVALID)
    return Principal(id=user.id, clinic_id=user.clinic_id, role=user.role)


def authenticate_agent(session: Session, key: str) -> Principal:
    found = session.execute(
        text("SELECT id, clinic_id FROM auth_find_api_key(:hash)"), {"hash": digest(key)}
    ).one_or_none()
    if found is None:
        raise Unauthorized(INVALID)
    use_clinic(session, found.clinic_id)
    # At most once a minute, never waiting, and committed at once: updating this row inside each
    # booking would make all of a clinic's calls queue behind one another.
    stale = (
        select(ApiKey.id)
        .where(
            ApiKey.clinic_id == found.clinic_id,
            ApiKey.id == found.id,
            or_(
                ApiKey.last_used_at.is_(None),
                ApiKey.last_used_at < func.now() - text("interval '1 minute'"),
            ),
        )
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    touched = session.execute(
        update(ApiKey)
        .where(ApiKey.clinic_id == found.clinic_id, ApiKey.id == stale)
        .values(last_used_at=func.now())
        .execution_options(synchronize_session=False)
    )
    if touched.rowcount:
        session.commit()
    return Principal(id=found.id, clinic_id=found.clinic_id, role="agent")


def get_principal(
    request: Request, session: SessionDep, bearer: BearerDep, api_key: ApiKeyDep
) -> Principal:
    if bearer is not None and api_key is not None:
        raise Unauthorized("send either Authorization or X-API-Key, not both")
    if bearer is not None:
        principal = authenticate_user(session, bearer.credentials)
    elif api_key is not None:
        principal = authenticate_agent(session, api_key)
    else:
        raise Unauthorized("missing credentials")
    request.state.log_fields = {
        "clinic_id": str(principal.clinic_id),
        "principal": f"{principal.role}:{principal.id}",
    }
    return principal


PrincipalDep = Annotated[Principal, Depends(get_principal)]
