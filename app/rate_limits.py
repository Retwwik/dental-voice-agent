"""Limits on failed logins, kept in Postgres so that every API process shares them.

The (email, IP) limit is the lowest, so someone guessing passwords mostly blocks themselves.
"""

import ipaddress
from datetime import timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.errors import TooManyRequests
from app.models import LoginAttempt
from app.security import digest

WINDOW = timedelta(minutes=15)
PAIR_LIMIT, EMAIL_LIMIT, IP_LIMIT = 5, 30, 30


def client_network(host: str) -> str:
    """One IPv6 customer controls a whole /64, so that counts as one address."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network((int(address), 64), strict=False))
    return str(address)


def reserve_login_attempt(session: Session, email: str, ip: str) -> None:
    """Count this attempt as a failure until forgive_login_attempts, or refuse it with 429.

    Counting before the password is checked stops parallel guesses from passing the limit.
    The caller must commit. Refused attempts are not counted, so a block always ends.
    """
    email_hash = digest(email)
    # Always email then IP, so two logins cannot deadlock.
    for key in (f"login-email:{email_hash}", f"login-ip:{ip}"):
        session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))

    now = session.scalar(select(func.clock_timestamp()))
    recent = session.scalars(
        select(LoginAttempt)
        .where(
            or_(LoginAttempt.email_hash == email_hash, LoginAttempt.ip == ip),
            LoginAttempt.created_at > now - WINDOW,
        )
        .order_by(LoginAttempt.created_at)
    ).all()
    same_email = [attempt for attempt in recent if attempt.email_hash == email_hash]
    same_ip = [attempt for attempt in recent if attempt.ip == ip]
    same_pair = [attempt for attempt in same_email if attempt.ip == ip]
    limits = ((same_pair, PAIR_LIMIT), (same_email, EMAIL_LIMIT), (same_ip, IP_LIMIT))
    waits = [
        attempts[-limit].created_at + WINDOW - now
        for attempts, limit in limits
        if len(attempts) >= limit
    ]
    if waits:
        raise TooManyRequests("too many failed logins; try again later", max(waits))

    session.add(LoginAttempt(email_hash=email_hash, ip=ip, created_at=now))
    session.flush()
    # Whoever gets this lock clears out old rows; nobody waits for it.
    if session.scalar(select(func.pg_try_advisory_xact_lock(func.hashtext("login-purge")))):
        session.execute(delete(LoginAttempt).where(LoginAttempt.created_at <= now - WINDOW))


def forgive_login_attempts(session: Session, email: str, ip: str) -> None:
    """After a successful login. Failures from other addresses still count."""
    session.execute(
        delete(LoginAttempt).where(LoginAttempt.email_hash == digest(email), LoginAttempt.ip == ip)
    )
