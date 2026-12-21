"""Slots that follow the rules by themselves: regeneration, and the daily top-up."""

from datetime import timedelta

import pytest
from helpers import IST, held, ist
from sqlalchemy import select, update
from test_blocks import block, unblock
from test_bookings import cancel, confirm
from test_rules import add_rule, insert_rule

from app import top_up
from app.db import SessionLocal
from app.models import Booking, Clinic, Doctor, Slot


def slots(db):
    db.rollback()
    query = select(Slot).order_by(Slot.start_ts).execution_options(populate_existing=True)
    return db.scalars(query).all()


def times(db, days=1):
    """Start times on the day that is `days` from today."""
    found = (slot.start_ts.astimezone(IST) for slot in slots(db))
    return [start.strftime("%H:%M") for start in found if start.date() == ist(days, 0).date()]


def rule_url(tenant, rule):
    return f"{tenant.doctor_url}/rules/{rule['id']}"


def slot_at(db, hour, minute=0, days=1):
    return next(slot for slot in slots(db) if slot.start_ts == ist(days, hour, minute))


def change(db, slot, **values):
    db.execute(update(Slot).where(Slot.id == slot.id).values(**values))
    db.commit()


def set_generated_to(db, days):
    db.execute(update(Doctor).values(slots_generated_to=ist(days, 0).date()))
    db.commit()


@pytest.fixture
def run(capsys):
    def run_top_up():
        capsys.readouterr()
        top_up.main()
        return capsys.readouterr().out.strip()

    return run_top_up


def test_a_new_rule_fills_the_window(client, db, tenant):
    assert client.patch(tenant.url, json={"slot_window_weeks": 3}).status_code == 200
    add_rule(client, tenant, ist(1, 0), "09:00", "10:00", 60)
    assert [slot.start_ts for slot in slots(db)] == [ist(days, 9) for days in (1, 8, 15)]
    assert all(slot.from_rule for slot in slots(db))


def test_the_default_window_is_eight_weeks(client, db, tenant):
    add_rule(client, tenant, ist(1, 0), "09:00", "10:00", 60)
    assert [slot.start_ts for slot in slots(db)] == [ist(1 + 7 * n, 9) for n in range(8)]


def test_changing_a_rule_replaces_only_what_no_longer_matches(client, db, tenant):
    rule = add_rule(client, tenant, ist(1, 0)).json()
    kept = {slot.id for slot in slots(db) if slot.start_ts.astimezone(IST).hour == 10}
    client.patch(rule_url(tenant, rule), json={"start_time": "10:00", "end_time": "11:30"})
    assert times(db) == times(db, days=8) == ["10:00", "10:30", "11:00"]
    assert kept <= {slot.id for slot in slots(db)}


def test_an_invalid_change_leaves_the_slots_alone(client, db, tenant):
    rule = add_rule(client, tenant, ist(1, 0)).json()
    before = {slot.id for slot in slots(db)}
    assert client.patch(rule_url(tenant, rule), json={"end_time": "08:00"}).status_code == 422
    assert {slot.id for slot in slots(db)} == before


def test_deleting_a_rule_keeps_slots_that_another_rule_covers(client, db, tenant):
    rule = add_rule(client, tenant, ist(1, 0), "09:00", "11:00").json()
    add_rule(client, tenant, ist(1, 0), "10:00", "12:00")
    client.delete(rule_url(tenant, rule))
    assert times(db) == ["10:00", "10:30", "11:00", "11:30"]


def test_held_booked_blocked_custom_and_moved_slots_survive(client, db, tenant, make_slot):
    make_slot(start=ist(1, 15))
    rule = add_rule(client, tenant, ist(1, 0), "09:00", "12:00").json()
    confirm(client, tenant, slot_at(db, 9))
    change(db, slot_at(db, 9, 30), **held())
    client.patch(f"{tenant.url}/slots/{slot_at(db, 10).id}", json={"status": "blocked"})
    moved = {"start_ts": ist(1, 13).isoformat(), "end_ts": ist(1, 13, 30).isoformat()}
    client.patch(f"{tenant.url}/slots/{slot_at(db, 10, 30).id}", json=moved)
    change(db, slot_at(db, 11), **held("call-2", expires_in=-1))  # open again, so removed
    client.delete(rule_url(tenant, rule))
    left = [(f"{slot.start_ts.astimezone(IST):%H:%M}", slot.status) for slot in slots(db)]
    assert left == [
        ("09:00", "booked"),
        ("09:30", "held"),
        ("10:00", "blocked"),
        ("13:00", "available"),
        ("15:00", "available"),
    ]


def test_past_slots_and_slots_from_before_this_feature_survive(client, db, tenant, make_slot):
    make_slot(start=ist(-1, 9), from_rule=True)
    make_slot(start=ist(1, 14))
    before = {slot.id for slot in slots(db)}
    rule = add_rule(client, tenant, ist(1, 0)).json()
    client.delete(rule_url(tenant, rule))
    assert {slot.id for slot in slots(db)} == before


def test_a_cancelled_booking_outlives_its_slot(client, db, tenant):
    rule = add_rule(client, tenant, ist(1, 0)).json()
    booking = confirm(client, tenant, slot_at(db, 9)).json()
    cancelled = cancel(client, tenant, booking).json()
    client.delete(rule_url(tenant, rule))
    assert slots(db) == []
    assert db.scalar(select(Booking.slot_id)) is None
    expected = cancelled | {"slot_id": None}
    assert client.get(f"{tenant.doctor_url}/bookings").json() == [expected]
    assert cancel(client, tenant, booking).json() == expected
    assert client.delete(tenant.doctor_url).status_code == 409


def test_rules_of_other_doctors_and_clinics_are_unaffected(client, db, tenant, other_tenant):
    add_rule(client, other_tenant, ist(1, 0), "09:00", "10:00", 60)
    theirs = {slot.id for slot in slots(db)}
    rule = add_rule(client, tenant, ist(1, 0), "09:00", "10:00", 60).json()
    client.delete(rule_url(tenant, rule))
    assert {slot.id for slot in slots(db)} == theirs


def test_the_timezone_can_change_once_the_rules_are_gone(client, tenant):
    rule = add_rule(client, tenant, ist(1, 0)).json()
    assert client.patch(tenant.url, json={"timezone": "Asia/Dubai"}).status_code == 409
    client.delete(rule_url(tenant, rule))
    assert client.patch(tenant.url, json={"timezone": "Asia/Dubai"}).status_code == 200


def test_unblocking_a_day_catches_up_with_the_rules(client, db, tenant):
    rule = add_rule(client, tenant, ist(1, 0)).json()
    block(client, tenant, 1)
    client.patch(rule_url(tenant, rule), json={"start_time": "10:00", "end_time": "11:30"})
    expected = [str(slot_at(db, 10).id), str(slot_at(db, 10, 30).id)]
    assert unblock(client, tenant, 1).json() == {"reopened_slot_ids": expected}
    assert times(db) == ["10:00", "10:30", "11:00"]
    assert {slot.status for slot in slots(db)} == {"available"}


def test_top_up_covers_every_clinic_and_can_be_rerun(db, tenant, other_tenant, run):
    db.execute(
        update(Clinic).where(Clinic.id == other_tenant.clinic_id).values(slot_window_weeks=2)
    )
    for owner in (tenant, other_tenant):
        insert_rule(db, owner, ist(1, 0), "09:00", "10:00", 60)
    assert run() == "clinics=2 created=10 removed=0 failed=0"
    assert run() == "clinics=2 created=0 removed=0 failed=0"


def test_top_up_adds_only_new_days(client, db, tenant, run):
    add_rule(client, tenant, ist(1, 0), "09:00", "10:00", 60)
    first, *_, last = slots(db)
    client.delete(f"{tenant.url}/slots/{first.id}")  # by hand, so it must not come back
    client.delete(f"{tenant.url}/slots/{last.id}")
    set_generated_to(db, 48)  # as if the last run had been a week ago
    assert run() == "clinics=1 created=1 removed=0 failed=0"
    assert [slot.start_ts for slot in slots(db)] == [ist(1 + 7 * n, 9) for n in range(1, 8)]


def test_top_up_after_a_long_gap_starts_today(client, db, tenant, run):
    insert_rule(db, tenant, ist(1, 0), "09:00", "10:00", 60)
    set_generated_to(db, -30)
    assert run() == "clinics=1 created=8 removed=0 failed=0"


def test_top_up_follows_a_longer_window_and_keeps_slots_past_a_shorter_one(client, db, tenant, run):
    add_rule(client, tenant, ist(1, 0), "09:00", "10:00", 60)
    client.patch(tenant.url, json={"slot_window_weeks": 10})
    assert run() == "clinics=1 created=2 removed=0 failed=0"
    client.patch(tenant.url, json={"slot_window_weeks": 4})
    assert run() == "clinics=1 created=0 removed=0 failed=0"


def test_top_up_removes_a_stale_slot_that_reopened(client, db, tenant, run):
    rule = add_rule(client, tenant, ist(1, 0)).json()
    booking = confirm(client, tenant, slot_at(db, 9)).json()
    client.delete(rule_url(tenant, rule))
    cancel(client, tenant, booking)
    assert times(db) == ["09:00"]
    assert run() == "clinics=1 created=0 removed=1 failed=0"
    assert slots(db) == []


def test_one_failure_does_not_stop_the_others(db, tenant, other_tenant, monkeypatch, capsys):
    for owner in (tenant, other_tenant):
        insert_rule(db, owner, ist(1, 0), "09:00", "10:00", 60)
    real = top_up.top_up_slots

    def fail_for_one(session, clinic, doctor_id):
        changes = real(session, clinic, doctor_id)
        if doctor_id == tenant.doctor_id:
            raise RuntimeError("a whole row")
        return changes

    monkeypatch.setattr(top_up, "top_up_slots", fail_for_one)
    with pytest.raises(SystemExit) as error:
        top_up.main()
    assert error.value.code == 1
    output = capsys.readouterr()
    assert output.out.strip() == "clinics=2 created=8 removed=0 failed=1"
    assert output.err.strip() == f"doctor_id={tenant.doctor_id} failed: RuntimeError"
    assert {slot.clinic_id for slot in slots(db)} == {other_tenant.clinic_id}


def test_top_up_of_a_clinic_works_under_row_level_security(db, tenant, other_tenant):
    for owner in (tenant, other_tenant):
        insert_rule(db, owner, ist(1, 0), "09:00", "10:00", 60)
    with SessionLocal() as session:
        changes, failed = top_up.top_up_clinic(session, tenant.clinic_id)
    assert (changes.created, changes.removed, failed) == (8, 0, 0)
    assert {slot.clinic_id for slot in slots(db)} == {tenant.clinic_id}


def test_removal_copes_with_a_dense_schedule(client, db, tenant):
    day = ist(1, 0)
    rules = [
        add_rule(client, tenant, day + timedelta(days=n), "00:00", "23:55", 5).json()
        for n in range(2)
    ]
    assert len(slots(db)) == 2 * 8 * 287
    client.delete(rule_url(tenant, rules[0]))
    assert len(slots(db)) == 8 * 287
