"""Access tokens. To move to another provider, such as AWS Cognito, replace read_access_token."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import jwt

from app.config import settings
from app.errors import Unauthorized
from app.models import User

ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
ALGORITHM = "HS256"
ISSUER = "dental-booking"
AUDIENCE = "dental-booking-api"


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    clinic_id: uuid.UUID
    issued_at: float


def issue_access_token(user: User, issued_at: datetime) -> str:
    """`issued_at` comes from the database clock, which also stamps users.tokens_revoked_at."""
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": str(user.id),
        "clinic_id": str(user.clinic_id),
        "role": user.role,
        # With microseconds, so a login just after logout-all is not mistaken for one before it.
        "iat": issued_at.timestamp(),
        "exp": issued_at + ACCESS_TOKEN_LIFETIME,
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)


def read_access_token(token: str) -> AccessClaims:
    """The role claim is for clients. The API uses the user's current role instead."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={
                "require": ["iss", "aud", "sub", "iat", "exp", "clinic_id", "role"],
                # The database clock may be slightly ahead of this machine's.
                "verify_iat": False,
            },
        )
        return AccessClaims(
            user_id=uuid.UUID(claims["sub"]),
            clinic_id=uuid.UUID(claims["clinic_id"]),
            issued_at=float(claims["iat"]),
        )
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError) as error:
        raise Unauthorized("invalid or expired credentials") from error
