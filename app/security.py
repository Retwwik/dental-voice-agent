"""Hashing for passwords, and for random secrets (refresh tokens and API keys)."""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# OWASP's Argon2id minimum. 20 logins at once use about 400 MB; the library default needs 1.3 GB.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
# Checked when the email is unknown, so that takes as long as a wrong password.
_NOBODY = _hasher.hash(secrets.token_urlsafe())

REFRESH_TOKEN_PREFIX = "dvr_"
API_KEY_PREFIX = "dva_"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(password_hash or _NOBODY, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def new_secret(prefix: str) -> str:
    """256 random bits. The prefix lets logs mask it and scanners recognise it."""
    return prefix + secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    """Plain SHA-256 is enough for random secrets, which cannot be guessed as passwords can."""
    return hashlib.sha256(secret.encode()).hexdigest()
