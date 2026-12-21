"""Races over real HTTP and real connections.

Each test locks the slots, starts every client, waits until Postgres reports all of them
blocked on a lock at once, then lets them go. The overlap is proven, not assumed.
"""

import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import httpx
import psycopg
import pytest
import uvicorn
from helpers import IST, held, owner_of
from sqlalchemy import func, select, text, update

from app.config import settings
from app.db import SessionLocal, owner_engine
from app.main import app
from app.models import AvailabilityRule, Booking, Doctor, LoginAttempt, RefreshToken, Slot, User
from app.security import hash_password
from app.top_up import top_up_clinic

PARALLEL = 50
# Shared by the client threads: setting up TLS 50 times is slow. Each request still gets its own
# connection, and race() proves the overlap.
HTTP = httpx.Client(timeout=60, trust_env=False, limits=httpx.Limits(max_connections=None))
WAITING = text(
    "SELECT count(*) FROM pg_stat_activity"
    " WHERE datname = current_database() AND wait_event_type = 'Lock'"
)

EVERY_SLOT = select(Slot.id).order_by(Slot.id).with_for_update()


@pytest.fixture(scope="module")
def live_url(database):
    # One connection and worker thread per request, plus those used by the test itself.
    assert settings.db_pool_size >= PARALLEL + 2
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert thread.is_alive() and time.monotonic() < deadline, "server did not start"
        time.sleep(0.01)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(timeout=10)


def race(action, count=PARALLEL, lock=EVERY_SLOT):
    """Run action(0..count-1) in threads, released only once all are blocked in Postgres."""
    with ThreadPoolExecutor(count) as pool:
        with owner_engine().connect() as gate, owner_engine().connect() as monitor:
            monitor = monitor.execution_options(isolation_level="AUTOCOMMIT")
            gate.execute(lock)
            futures = [pool.submit(action, n) for n in range(count)]
            deadline = time.monotonic() + 30
            while (waiting := monitor.scalar(WAITING)) < count:
                if time.monotonic() > deadline:
                    gate.rollback()
                    pytest.fail(f"only {waiting} of {count} clients overlapped")
                time.sleep(0.01)
            gate.rollback()
        return [future.result(timeout=30) for future in futures]


def post(url, body):
    return HTTP.post(url, json=body, headers=owner_of(url))


def booking_body(slot, n, **fields):
    return {
        "slot_id": str(slot.id),
        "patient_name": f"Patient {n}",
        "patient_phone": f"+9198765432{n:02d}",
    } | fields


def test_50_parallel_bookings_have_one_winner(live_url, db, tenant, make_slot):
    slot = make_slot()
    url = f"{live_url}{tenant.url}/bookings"
    responses = race(lambda n: post(url, booking_body(slot, n)))
    assert Counter(r.status_code for r in responses) == {201: 1, 409: PARALLEL - 1}
    (winner,) = [r.json() for r in responses if r.status_code == 201]
    assert [b.booking_id for b in db.scalars(select(Booking))] == [uuid.UUID(winner["booking_id"])]


def test_50_parallel_calls_holding_one_slot_have_one_winner(live_url, db, tenant, make_slot):
    slot = make_slot()
    url = f"{live_url}{tenant.url}/slots/{slot.id}/hold"
    responses = race(lambda n: post(url, {"call_id": f"call-{n}"}))
    assert Counter(r.status_code for r in responses) == {200: 1, 409: PARALLEL - 1}
    (winner,) = [r.json() for r in responses if r.status_code == 200]
    db.refresh(slot)
    assert str(slot.hold_token) == winner["hold_token"]


def test_50_parallel_retries_of_one_confirm_make_one_booking(live_url, db, tenant, make_slot):
    slot = make_slot(**held())
    url, token = f"{live_url}{tenant.url}/bookings", str(slot.hold_token)
    responses = race(lambda n: post(url, booking_body(slot, 0, hold_token=token)))
    assert Counter(r.status_code for r in responses) == {201: 1, 200: PARALLEL - 1}
    assert len({r.json()["booking_id"] for r in responses}) == 1
    assert db.scalar(select(func.count()).select_from(Booking)) == 1


def test_50_parallel_patients_sharing_one_token_have_one_winner(live_url, db, tenant, make_slot):
    slot = make_slot(**held())
    url, token = f"{live_url}{tenant.url}/bookings", str(slot.hold_token)
    responses = race(lambda n: post(url, booking_body(slot, n, hold_token=token)))
    assert Counter(r.status_code for r in responses) == {201: 1, 409: PARALLEL - 1}
    assert db.scalar(select(func.count()).select_from(Booking)) == 1


def test_one_call_racing_for_50_slots_ends_with_one_hold(live_url, db, tenant, make_slot):
    slots = [make_slot() for _ in range(PARALLEL)]
    url = f"{live_url}{tenant.url}/slots"
    responses = race(lambda n: post(f"{url}/{slots[n].id}/hold", {"call_id": "call-1"}))
    assert {r.status_code for r in responses} == {200}
    assert db.scalar(select(func.count()).where(Slot.status == "held")) == 1


def test_calls_swapping_slots_do_not_deadlock(live_url, db, tenant, make_slot):
    slots = [make_slot(**held("call-0")), make_slot(**held("call-1"))]
    url = f"{live_url}{tenant.url}/slots"
    responses = race(
        lambda n: post(f"{url}/{slots[1 - n].id}/hold", {"call_id": f"call-{n}"}), count=2
    )
    assert [r.status_code for r in responses] == [409, 409]
    for n, slot in enumerate(slots):
        db.refresh(slot)
        assert (slot.status, slot.held_by_call_id) == ("held", f"call-{n}")


def test_a_slot_booked_while_its_rule_is_deleted_survives(live_url, db, tenant):
    day = datetime.now(IST).date() + timedelta(days=1)
    rule = {"weekday": day.weekday(), "start_time": "09:00", "end_time": "10:00"}
    rule = post(f"{live_url}{tenant.doctor_url}/rules", rule | {"slot_minutes": 30}).json()
    slot = db.scalars(select(Slot).order_by(Slot.start_ts)).first()
    db.rollback()
    url = f"{live_url}{tenant.doctor_url}/rules/{rule['id']}"
    with ThreadPoolExecutor(1) as pool, owner_engine().connect() as monitor:
        monitor = monitor.execution_options(isolation_level="AUTOCOMMIT")
        # Booked but not committed: the deletion has already chosen this slot and must wait.
        db.execute(update(Slot).where(Slot.id == slot.id).values(status="booked"))
        deletion = pool.submit(HTTP.delete, url, headers=owner_of(url))
        try:
            deadline = time.monotonic() + 30
            while not monitor.scalar(WAITING):
                assert time.monotonic() < deadline, "the deletion did not wait"
                time.sleep(0.01)
        finally:
            db.commit()
        assert deletion.result(timeout=30).status_code == 204
    assert db.scalars(select(Slot.id)).all() == [slot.id]


def test_parallel_top_ups_create_each_slot_once(db, tenant):
    fields = {"weekday": 0, "start_time": "09:00", "end_time": "10:00", "slot_minutes": 30}
    db.add(AvailabilityRule(clinic_id=tenant.clinic_id, doctor_id=tenant.doctor_id, **fields))
    db.commit()

    def top_up(_):
        with SessionLocal() as session:
            return top_up_clinic(session, tenant.clinic_id)

    results = race(top_up, count=5, lock=select(Doctor.id).with_for_update())
    assert sum(failed for _, failed in results) == 0
    created = sorted(changes.created for changes, _ in results)
    assert created[:4] == [0] * 4
    assert created[4] == db.scalar(select(func.count()).select_from(Slot)) >= 14


def test_sql_level_race_has_one_winner(db, make_slot):
    """The bare UPDATE, without the API, on 50 separate connections."""
    slot = make_slot()
    dsn = owner_engine().url.set(drivername="postgresql").render_as_string(hide_password=False)

    def book(_):
        with psycopg.connect(dsn) as connection:
            return connection.execute(
                "UPDATE slots SET status = 'booked' WHERE id = %s AND status = 'available'",
                (slot.id,),
            ).rowcount

    assert Counter(race(book)) == {1: 1, 0: PARALLEL - 1}
    db.refresh(slot)
    assert slot.status == "booked"


@pytest.fixture
def user(db, tenant):
    row = User(
        clinic_id=tenant.clinic_id,
        email="asha@alpha.example",
        password_hash=hash_password("correct horse battery"),
        role="staff",
    )
    db.add(row)
    db.commit()
    return row


def test_50_parallel_refreshes_of_one_token_have_one_winner(live_url, db, user):
    login = {"email": user.email, "password": "correct horse battery"}
    token = post(f"{live_url}/auth/login", login).json()["refresh_token"]
    body = {"refresh_token": token}
    responses = race(
        lambda n: post(f"{live_url}/auth/refresh", body), lock=select(User.id).with_for_update()
    )
    assert Counter(r.status_code for r in responses) == {200: 1, 401: PARALLEL - 1}
    # The losers look like token theft, so even the winner's new token is revoked.
    revoked = db.scalars(select(RefreshToken.revoked_at)).all()
    assert len(revoked) == 2 and None not in revoked


def test_50_parallel_guesses_cannot_pass_the_login_limit(live_url, db, user):
    body = {"email": user.email, "password": "guess"}
    responses = race(
        lambda n: post(f"{live_url}/auth/login", body),
        lock=text("LOCK TABLE login_attempts IN ACCESS EXCLUSIVE MODE"),
    )
    assert Counter(r.status_code for r in responses) == {401: 5, 429: PARALLEL - 5}
    assert db.scalar(select(func.count()).select_from(LoginAttempt)) == 5
