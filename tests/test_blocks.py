from helpers import held, ist
from sqlalchemy import select

from app.models import Booking, Slot


def block(client, tenant, days):
    body = {"date": ist(days, 0).date().isoformat()}
    return client.post(f"{tenant.doctor_url}/block-day", json=body)


def unblock(client, tenant, days):
    body = {"date": ist(days, 0).date().isoformat()}
    return client.post(f"{tenant.doctor_url}/unblock-day", json=body)


def slots(db):
    db.rollback()
    return db.scalars(
        select(Slot).order_by(Slot.start_ts).execution_options(populate_existing=True)
    ).all()


def test_blocking_covers_the_whole_local_day(client, db, tenant, make_slot):
    make_slot(start=ist(1, 10))
    make_slot(start=ist(1, 12), **held())
    neighbour = make_slot(start=ist(2, 0))
    assert block(client, tenant, 1).status_code == 200
    *day, after = slots(db)
    assert {slot.status for slot in day} == {"blocked"}
    assert all(slot.hold_token is None for slot in day)
    assert (day[0].start_ts, day[-1].end_ts) == (ist(1, 0), ist(2, 0))
    assert all(a.end_ts == b.start_ts for a, b in zip(day, day[1:], strict=False))
    assert (after.id, after.status) == (neighbour.id, "available")


def test_bookings_survive_and_are_reported(client, db, tenant, make_slot):
    slot = make_slot(start=ist(1, 10), status="booked")
    booking = Booking(
        clinic_id=tenant.clinic_id,
        doctor_id=tenant.doctor_id,
        slot_id=slot.id,
        start_ts=slot.start_ts,
        end_ts=slot.end_ts,
        patient_name="Asha",
        patient_phone="+919876543210",
        language="hi",
    )
    db.add(booking)
    db.commit()
    (reported,) = block(client, tenant, 1).json()["existing_bookings"]
    assert reported["booking_id"] == str(booking.booking_id)
    assert reported["start_ts"].endswith("T10:00:00+05:30")
    db.refresh(slot)
    assert (slot.status, slot.block_on_cancel) == ("booked", True)


def test_nothing_can_be_opened_on_a_blocked_day(client, db, tenant):
    block(client, tenant, 1)
    day = ist(1, 0).date()
    rule = {
        "weekday": day.weekday(),
        "start_time": "09:00",
        "end_time": "11:00",
        "slot_minutes": 30,
    }
    client.post(f"{tenant.doctor_url}/rules", json=rule)
    body = {"from_date": day.isoformat(), "to_date": day.isoformat()}
    generated = client.post(f"{tenant.doctor_url}/slots/generate", json=body)
    assert generated.json() == {"created": 0}
    custom = {"start_ts": ist(1, 12, 20).isoformat(), "end_ts": ist(1, 12, 40).isoformat()}
    assert client.post(f"{tenant.doctor_url}/slots", json=custom).status_code == 409


def test_blocking_twice_adds_nothing(client, db, tenant):
    assert block(client, tenant, 1).json() == block(client, tenant, 1).json()
    assert len(slots(db)) == 1


def test_past_days_and_other_clinics_are_rejected(client, tenant, other_tenant):
    assert block(client, tenant, -1).status_code == 422
    url = f"{other_tenant.url}/doctors/{tenant.doctor_id}/block-day"
    assert client.post(url, json={"date": ist(1, 0).date().isoformat()}).status_code == 404


def test_unblocking_restores_the_day(client, db, tenant, make_slot):
    make_slot(start=ist(1, 10))
    make_slot(start=ist(1, 11), status="blocked")  # blocked by itself, before the day was
    make_slot(start=ist(1, 12), **held(expires_in=-1))
    make_slot(start=ist(2, 9), status="blocked")
    before = [(slot.id, slot.start_ts, slot.end_ts) for slot in slots(db)]
    block(client, tenant, 1)
    block(client, tenant, 1)  # blocking twice does not lose track
    response = unblock(client, tenant, 1)
    after = slots(db)
    assert [(slot.id, slot.start_ts, slot.end_ts) for slot in after] == before
    assert [slot.status for slot in after] == ["available", "blocked", "available", "blocked"]
    assert response.json() == {"reopened_slot_ids": [str(after[0].id), str(after[2].id)]}
    assert unblock(client, tenant, 1).json() == {"reopened_slot_ids": []}


def test_unblocking_keeps_bookings_and_lets_cancelling_reopen(client, db, tenant, make_slot):
    slot = make_slot(start=ist(1, 10))
    body = {"slot_id": str(slot.id), "patient_name": "Asha", "patient_phone": "+919876543210"}
    booking = client.post(f"{tenant.url}/bookings", json=body).json()
    block(client, tenant, 1)
    assert unblock(client, tenant, 1).json() == {"reopened_slot_ids": []}
    (kept,) = slots(db)
    assert (kept.id, kept.status, kept.start_ts) == (slot.id, "booked", ist(1, 10))
    assert client.get(f"{tenant.doctor_url}/bookings").json() == [booking]
    client.post(f"{tenant.url}/bookings/{booking['booking_id']}/cancel")
    assert slots(db)[0].status == "available"


def test_a_booking_cancelled_while_blocked_reopens_with_the_day(client, db, tenant, make_slot):
    slot = make_slot(start=ist(1, 10))
    body = {"slot_id": str(slot.id), "patient_name": "Asha", "patient_phone": "+919876543210"}
    booking = client.post(f"{tenant.url}/bookings", json=body).json()
    block(client, tenant, 1)
    client.post(f"{tenant.url}/bookings/{booking['booking_id']}/cancel")
    assert {slot.status for slot in slots(db)} == {"blocked"}
    assert unblock(client, tenant, 1).json() == {"reopened_slot_ids": [str(slot.id)]}


def test_slots_edited_on_a_blocked_day_are_left_alone(client, db, tenant, make_slot):
    make_slot(start=ist(1, 10))
    block(client, tenant, 1)
    before, closed, after = slots(db)
    url = f"{tenant.url}/slots"
    client.patch(f"{url}/{before.id}", json={"status": "available"})  # opened on purpose
    client.patch(f"{url}/{closed.id}", json={"status": "blocked"})  # blocked on purpose
    client.patch(f"{url}/{after.id}", json={})  # changes nothing
    unblock(client, tenant, 1)
    left = [(slot.id, slot.status) for slot in slots(db)]
    assert left == [(before.id, "available"), (closed.id, "blocked")]


def test_unblocking_rejects_past_days(client, tenant):
    assert unblock(client, tenant, -1).status_code == 422
