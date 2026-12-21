import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def ist(days: int, hour: int, minute: int = 0) -> datetime:
    """A clinic-local time `days` from today."""
    day = datetime.now(IST).date() + timedelta(days=days)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)


def held(call_id: str = "call-1", expires_in: int = 120) -> dict:
    """Slot fields for a hold; a negative expires_in makes it expired."""
    return {
        "status": "held",
        "hold_token": uuid.uuid4(),
        "held_by_call_id": call_id,
        "hold_expires_at": datetime.now(UTC) + timedelta(seconds=expires_in),
    }


OWNER_TOKENS = {}  # clinic id -> access token, filled by make_tenant


def owner_of(url: str) -> dict:
    """Credentials for the owner of the clinic in a URL.

    Lets the feature tests reach the clinic filters in the queries. test_access.py covers what
    happens when the credential and the clinic do not match.
    """
    _, found, rest = str(url).partition("/clinics/")
    token = OWNER_TOKENS.get(rest.split("/")[0]) if found else None
    return {"Authorization": f"Bearer {token}"} if token else {}
