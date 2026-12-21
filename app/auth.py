"""Login and sessions.

Refresh tokens are single-use. Presenting a used one means it was copied, so its whole family
(everything descended from the same login) is revoked. Clients must send one refresh at a time.

Browsers get the refresh token as a cookie that scripts cannot read; other clients get it in the
JSON body. Requests that set or use the cookie must come from an allowed origin (CSRF).
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.config import settings
from app.credentials import PrincipalDep
from app.db import SessionDep, use_clinic
from app.errors import Forbidden, Unauthorized
from app.fields import Email
from app.models import RefreshToken, User
from app.rate_limits import client_network, forgive_login_attempts, reserve_login_attempt
from app.security import REFRESH_TOKEN_PREFIX, digest, new_secret, verify_password
from app.tokens import ACCESS_TOKEN_LIFETIME, issue_access_token

logger = logging.getLogger("app.auth")

REFRESH_TOKEN_LIFETIME = timedelta(days=7)
COOKIE_NAME = "__Secure-refresh_token"
COOKIE = {
    "key": COOKIE_NAME,
    "path": "/auth",
    "secure": True,
    "httponly": True,
    "samesite": "strict",
}


def never_cache(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(never_cache)])


class LoginRequest(BaseModel):
    email: Email
    password: Annotated[str, StringConstraints(max_length=1024)]
    refresh_token_in: Literal["body", "cookie"] = Field(
        default="body", description="Browser apps should use cookie."
    )


class RefreshTokenBody(BaseModel):
    """Leave out when the refresh token is in the cookie."""

    refresh_token: Annotated[str, StringConstraints(max_length=200)] | None = None


class TokensOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = int(ACCESS_TOKEN_LIFETIME.total_seconds())
    refresh_token: str | None = Field(description="null when it was set as a cookie")


def lock_user(session: Session, clinic_id: uuid.UUID, user_id: uuid.UUID) -> User | None:
    """Serialise changes to one user's sessions, so logout-all cannot miss a new token."""
    return session.scalar(
        select(User)
        .where(User.clinic_id == clinic_id, User.id == user_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )


def issue_tokens(session: Session, user: User, family_id: uuid.UUID) -> tuple[str, str]:
    """An access token and a refresh token. The user must be locked."""
    now: datetime = session.scalar(select(func.clock_timestamp()))
    refresh_token = new_secret(REFRESH_TOKEN_PREFIX)
    session.add(
        RefreshToken(
            clinic_id=user.clinic_id,
            user_id=user.id,
            family_id=family_id,
            token_hash=digest(refresh_token),
            created_at=now,
            expires_at=now + REFRESH_TOKEN_LIFETIME,
        )
    )
    session.flush()
    return issue_access_token(user, now), refresh_token


def _revoke(session: Session, clinic_id: uuid.UUID, which) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.clinic_id == clinic_id, RefreshToken.revoked_at.is_(None), which)
        .values(revoked_at=func.now())
        .execution_options(synchronize_session=False)
    )


def revoke_all_tokens(session: Session, user: User) -> None:
    """End every session, including access tokens already issued. The user must be locked."""
    user.tokens_revoked_at = session.scalar(select(func.clock_timestamp()))
    session.flush()
    _revoke(session, user.clinic_id, RefreshToken.user_id == user.id)


def log_in(session: Session, email: str, password: str, ip: str) -> tuple[str, str]:
    reserve_login_attempt(session, email, ip)
    session.commit()
    found = session.execute(
        text("SELECT id, clinic_id, password_hash FROM auth_find_user(:email)"), {"email": email}
    ).one_or_none()
    session.commit()  # hashing is slow; do not keep a connection meanwhile
    if verify_password(found.password_hash if found else None, password):
        use_clinic(session, found.clinic_id)
        user = lock_user(session, found.clinic_id, found.id)
        if user is not None and user.is_active:
            forgive_login_attempts(session, email, ip)
            session.execute(
                delete(RefreshToken).where(
                    RefreshToken.clinic_id == user.clinic_id,
                    RefreshToken.user_id == user.id,
                    RefreshToken.expires_at < func.now(),
                )
            )
            tokens = issue_tokens(session, user, family_id=uuid.uuid4())
            session.commit()
            return tokens
    logger.warning("login failed")
    raise Unauthorized("wrong email or password")


def refresh(session: Session, token: str) -> tuple[str, str]:
    """Swap a refresh token for new tokens. Of several simultaneous attempts, one succeeds."""
    invalid = Unauthorized("invalid refresh token")
    user = _lock_token_owner(session, token)
    if user is None or not user.is_active:
        raise invalid
    this_token = (
        RefreshToken.clinic_id == user.clinic_id,
        RefreshToken.token_hash == digest(token),
    )
    family_id = session.scalar(
        update(RefreshToken)
        .where(
            *this_token,
            RefreshToken.used_at.is_(None),
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > func.now(),
        )
        .values(used_at=func.now())
        .returning(RefreshToken.family_id)
        .execution_options(synchronize_session=False)
    )
    if family_id is None:
        reused = session.scalar(
            select(RefreshToken.family_id).where(*this_token, RefreshToken.used_at.is_not(None))
        )
        if reused is not None:
            logger.warning("refresh token reused", extra={"fields": {"user_id": str(user.id)}})
            _revoke(session, user.clinic_id, RefreshToken.family_id == reused)
            session.commit()  # must survive the error below
        raise invalid
    tokens = issue_tokens(session, user, family_id)
    session.commit()
    return tokens


def log_out(session: Session, token: str) -> None:
    """End this login. Does not reveal whether the token was valid."""
    user = _lock_token_owner(session, token)
    if user is None:
        return
    family_id = session.scalar(
        select(RefreshToken.family_id).where(
            RefreshToken.clinic_id == user.clinic_id, RefreshToken.token_hash == digest(token)
        )
    )
    _revoke(session, user.clinic_id, RefreshToken.family_id == family_id)
    session.commit()


def _lock_token_owner(session: Session, token: str) -> User | None:
    found = session.execute(
        text("SELECT clinic_id, user_id FROM auth_find_refresh_token(:hash)"),
        {"hash": digest(token)},
    ).one_or_none()
    if found is None:
        return None
    use_clinic(session, found.clinic_id)
    return lock_user(session, found.clinic_id, found.user_id)


def require_allowed_origin(request: Request) -> None:
    """Browsers always send Origin on a POST, and pages cannot fake it.

    SameSite=Strict alone would still let other subdomains of the same site use the cookie.
    """
    if request.headers.get("origin") not in settings.allowed_origins:
        raise Forbidden("this origin may not use the refresh cookie")


def presented_token(request: Request, body: RefreshTokenBody | None) -> tuple[str, bool]:
    """The refresh token, and whether it came from the cookie. The body wins."""
    if body is not None and body.refresh_token is not None:
        return body.refresh_token, False
    cookie = request.cookies.get(COOKIE_NAME)
    if cookie is None:
        raise Unauthorized("missing refresh token")
    require_allowed_origin(request)
    return cookie, True


def send_tokens(response: Response, tokens: tuple[str, str], in_cookie: bool) -> TokensOut:
    access_token, refresh_token = tokens
    if not in_cookie:
        return TokensOut(access_token=access_token, refresh_token=refresh_token)
    max_age = int(REFRESH_TOKEN_LIFETIME.total_seconds())
    response.set_cookie(value=refresh_token, max_age=max_age, **COOKIE)
    return TokensOut(access_token=access_token, refresh_token=None)


@router.post("/login")
def login_route(
    body: LoginRequest, request: Request, response: Response, session: SessionDep
) -> TokensOut:
    in_cookie = body.refresh_token_in == "cookie"
    if in_cookie:
        require_allowed_origin(request)
    ip = client_network(request.client.host if request.client else "unknown")
    return send_tokens(response, log_in(session, body.email, body.password, ip), in_cookie)


@router.post("/refresh")
def refresh_route(
    request: Request,
    response: Response,
    session: SessionDep,
    body: RefreshTokenBody | None = None,
) -> TokensOut:
    """The new refresh token is returned the way the old one was sent."""
    token, in_cookie = presented_token(request, body)
    return send_tokens(response, refresh(session, token), in_cookie)


@router.post("/logout", status_code=204)
def logout_route(
    request: Request,
    response: Response,
    session: SessionDep,
    body: RefreshTokenBody | None = None,
) -> None:
    """End this login. Its access token still works until it expires; see logout-all."""
    token, in_cookie = presented_token(request, body)
    log_out(session, token)
    if in_cookie:
        response.delete_cookie(**COOKIE)


@router.post("/logout-all", status_code=204)
def logout_all_route(principal: PrincipalDep, response: Response, session: SessionDep) -> None:
    """End all of this user's logins at once, access tokens included."""
    if principal.role == "agent":
        raise Forbidden("API keys cannot log out")
    user = lock_user(session, principal.clinic_id, principal.id)
    if user is not None:
        revoke_all_tokens(session, user)
        session.commit()
    response.delete_cookie(**COOKIE)
