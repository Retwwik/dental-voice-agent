"""Who may call what. Every endpoint is listed here, and a new one fails the tests until it is."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from helpers import ist
from sqlalchemy import func, select, update

from app.main import app
from app.models import ApiKey, AvailabilityRule, Base, Booking, User
from app.security import digest, new_secret
from app.tokens import issue_access_token

DAY = ist(3, 0).date().isoformat()
DAYS = {"from_date": DAY, "to_date": DAY}
SLOT = {"start_ts": ist(3, 9).isoformat(), "end_ts": ist(3, 10).isoformat()}
RULE = {"weekday": 1, "start_time": "09:00", "end_time": "10:00", "slot_minutes": 30}
PATIENT = {"patient_name": "Asha", "patient_phone": "+919876543210"}

OWNER, USERS, EVERYONE = {"owner"}, {"owner", "staff"}, {"owner", "staff", "agent"}
CLINIC = "/clinics/{clinic_id}"
DOCTOR = f"{CLINIC}/doctors/{{doctor_id}}"

PUBLIC = {
    ("GET", "/health"),
    ("POST", "/auth/login"),
    ("POST", "/auth/refresh"),
    ("POST", "/auth/logout"),
}
# (method, path): (roles allowed, a valid body, or a valid query for GET)
PROTECTED = {
    ("POST", "/auth/logout-all"): (USERS, None),
    ("GET", CLINIC): (EVERYONE, None),
    ("PATCH", CLINIC): (OWNER, {"agent_name": "Mira"}),
    ("GET", f"{CLINIC}/users"): (OWNER, None),
    ("POST", f"{CLINIC}/users"): (OWNER, {"email": "new@x.example", "password": "p" * 12}),
    ("PATCH", f"{CLINIC}/users/{{user_id}}"): (OWNER, {"is_active": False}),
    ("DELETE", f"{CLINIC}/users/{{user_id}}"): (OWNER, None),
    ("GET", f"{CLINIC}/api-keys"): (OWNER, None),
    ("POST", f"{CLINIC}/api-keys"): (OWNER, {"name": "agent"}),
    ("POST", f"{CLINIC}/api-keys/{{key_id}}/revoke"): (OWNER, None),
    ("GET", f"{CLINIC}/doctors"): (USERS, None),
    ("POST", f"{CLINIC}/doctors"): (OWNER, {"name": "Dr. New"}),
    ("GET", DOCTOR): (USERS, None),
    ("PATCH", DOCTOR): (OWNER, {"name": "Dr. Renamed"}),
    ("DELETE", DOCTOR): (OWNER, None),
    ("GET", f"{CLINIC}/slots"): (EVERYONE, None),
    ("PATCH", f"{CLINIC}/slots/{{slot_id}}"): (USERS, {"status": "blocked"}),
    ("DELETE", f"{CLINIC}/slots/{{slot_id}}"): (USERS, None),
    ("POST", f"{CLINIC}/slots/{{slot_id}}/hold"): (EVERYONE, {"call_id": "call-1"}),
    ("POST", f"{CLINIC}/bookings"): (EVERYONE, PATIENT | {"slot_id": "{slot_id}"}),
    ("POST", f"{CLINIC}/bookings/{{booking_id}}/cancel"): (EVERYONE, None),
    ("GET", f"{CLINIC}/bookings"): (USERS, DAYS | {"doctor_id": "{doctor_id}"}),
    ("GET", f"{DOCTOR}/slots"): (USERS, DAYS),
    ("POST", f"{DOCTOR}/slots"): (USERS, SLOT),
    ("POST", f"{DOCTOR}/slots/generate"): (USERS, DAYS),
    ("GET", f"{DOCTOR}/bookings"): (USERS, None),
    ("POST", f"{DOCTOR}/block-day"): (USERS, {"date": DAY}),
    ("POST", f"{DOCTOR}/unblock-day"): (USERS, {"date": DAY}),
    ("GET", f"{DOCTOR}/rules"): (USERS, None),
    ("POST", f"{DOCTOR}/rules"): (USERS, RULE),
    ("PATCH", f"{DOCTOR}/rules/{{rule_id}}"): (USERS, {"slot_minutes": 20}),
    ("DELETE", f"{DOCTOR}/rules/{{rule_id}}"): (USERS, None),
}
CLINIC_ROUTES = [route for route in PROTECTED if route[1].startswith(CLINIC)]


def every(routes):
    return pytest.mark.parametrize("route", routes, ids=" ".join)


@pytest.fixture
def populate(db, make_slot):
    """Give a clinic one of everything, and credentials for each role."""

    def fill(owner):
        ids = {"clinic_id": owner.clinic_id, "doctor_id": owner.doctor_id}
        slot, booked = make_slot(owner=owner), make_slot(owner=owner, status="booked")
        times = {"start_ts": booked.start_ts, "end_ts": booked.end_ts}
        booking = Booking(**ids, **PATIENT, **times, slot_id=booked.id, language="en")
        rule = AvailabilityRule(**ids, **RULE)
        staff = User(
            clinic_id=owner.clinic_id,
            email=f"staff@{owner.clinic_id}.example",
            password_hash="x",
            role="staff",
        )
        secret = new_secret("dva_")
        key = ApiKey(clinic_id=owner.clinic_id, name="agent", key_hash=digest(secret))
        db.add_all([booking, rule, staff, key])
        db.commit()
        token = issue_access_token(staff, datetime.now(UTC))
        return SimpleNamespace(
            ids={
                "clinic_id": owner.clinic_id,
                "doctor_id": owner.doctor_id,
                "slot_id": slot.id,
                "booking_id": booking.booking_id,
                "rule_id": rule.id,
                "user_id": staff.id,
                "key_id": key.id,
            },
            staff=staff,
            headers={
                "owner": {"Authorization": f"Bearer {owner.token}"},
                "staff": {"Authorization": f"Bearer {token}"},
                "agent": {"X-API-Key": secret},
            },
        )

    return fill


@pytest.fixture
def ours(tenant, populate):
    return populate(tenant)


@pytest.fixture
def theirs(other_tenant, populate):
    return populate(other_tenant)


def call(client, route, ids, headers):
    method, path = route
    data = PROTECTED[route][1]
    if data:
        # A value such as "{slot_id}" stands for that ID.
        data = {k: str(ids[k]) if v == f"{{{k}}}" else v for k, v in data.items()}
    sent = {"params": data} if method == "GET" else {"json": data}
    return client.request(method, path.format(**ids), headers=headers, **sent)


def rows_of(db, clinic_id):
    """Every row a clinic has, to compare before and after."""
    db.rollback()
    rows = {}
    for table in Base.metadata.sorted_tables:
        if table.name != "login_attempts":
            column = table.c.id if table.name == "clinics" else table.c.clinic_id
            rows[table.name] = set(map(str, db.execute(select(table).where(column == clinic_id))))
    return rows


def test_every_endpoint_is_listed():
    operations = {
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }
    assert operations == PUBLIC | set(PROTECTED)


@every(PROTECTED)
def test_missing_and_invalid_credentials_are_refused(anonymous, db, ours, route):
    now = datetime.now(UTC)
    expired = issue_access_token(ours.staff, now - timedelta(minutes=16))
    before_logout = issue_access_token(ours.staff, now - timedelta(minutes=1))
    revoked = ours.headers["agent"]
    db.execute(update(ApiKey).values(revoked_at=func.now()))
    db.execute(update(User).where(User.id == ours.staff.id).values(tokens_revoked_at=now))
    db.commit()
    for headers in (
        {},
        {"Authorization": "Bearer nonsense"},
        {"Authorization": f"Basic {expired}"},
        {"Authorization": f"Bearer {expired}"},
        {"Authorization": f"Bearer {before_logout}"},
        {"X-API-Key": "dva_unknown"},
        revoked,
        ours.headers["owner"] | {"X-API-Key": "dva_unknown"},
    ):
        response = call(anonymous, route, ours.ids, headers)
        assert response.status_code == 401, headers
        assert response.headers["www-authenticate"] == "Bearer"


@every(PROTECTED)
@pytest.mark.parametrize("role", sorted(EVERYONE))
def test_roles(anonymous, ours, route, role):
    response = call(anonymous, route, ours.ids, ours.headers[role])
    if role in PROTECTED[route][0]:
        # 409: this doctor and this booking have history, so some changes conflict.
        assert response.status_code in (200, 201, 204, 409), response.text
    else:
        assert response.status_code == 403


@every(CLINIC_ROUTES)
def test_another_clinic_looks_missing_and_is_unchanged(anonymous, db, ours, theirs, route):
    before = rows_of(db, theirs.ids["clinic_id"])
    nowhere = theirs.ids | {"clinic_id": uuid.uuid4()}
    for headers in ours.headers.values():
        response = call(anonymous, route, theirs.ids, headers)
        assert response.status_code == 404
        # Nothing tells a real clinic from one that does not exist.
        assert response.json() == call(anonymous, route, nowhere, headers).json()
    assert rows_of(db, theirs.ids["clinic_id"]) == before


@every([route for route in CLINIC_ROUTES if route[1].count("{") > 1 or "/bookings" in route[1]])
def test_another_clinics_ids_look_missing_in_our_own_url(anonymous, db, ours, theirs, route):
    before = rows_of(db, theirs.ids["clinic_id"])
    ids = theirs.ids | {"clinic_id": ours.ids["clinic_id"]}
    assert call(anonymous, route, ids, ours.headers["owner"]).status_code == 404
    if "rule_id" in route[1]:
        ids["doctor_id"] = ours.ids["doctor_id"]
        assert call(anonymous, route, ids, ours.headers["owner"]).status_code == 404
    assert rows_of(db, theirs.ids["clinic_id"]) == before


def test_listing_shows_only_our_own_slots(anonymous, ours, theirs):
    slots = anonymous.get(f"/clinics/{ours.ids['clinic_id']}/slots", headers=ours.headers["agent"])
    assert [slot["id"] for slot in slots.json()] == [str(ours.ids["slot_id"])]


def test_key_use_is_recorded_without_waiting_for_other_calls(anonymous, db, ours):
    def use():
        return call(anonymous, ("GET", f"{CLINIC}/slots"), ours.ids, ours.headers["agent"])

    last_used = select(ApiKey.last_used_at)
    db.execute(select(ApiKey).with_for_update())  # as if another call were updating it
    with ThreadPoolExecutor(1) as pool:
        try:
            assert pool.submit(use).result(timeout=5).status_code == 200
        finally:
            db.rollback()
    assert db.scalar(last_used) is None
    db.rollback()
    use()
    first = db.scalar(last_used)
    assert first is not None
    db.rollback()
    use()
    assert db.scalar(last_used) == first  # at most once a minute
