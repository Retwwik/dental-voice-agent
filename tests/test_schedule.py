"""What the doctor app reads: a doctor's whole calendar, and the clinic's bookings."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from helpers import held, ist

from app.models import Booking, Doctor


def day(offset):
    return ist(offset, 0).date().isoformat()


def days(first, last=None):
    return {"from_date": day(first), "to_date": day(first if last is None else last)}


BAD_RANGES = [
    {},
    {"from_date": day(1)},
    days(2, 1),
    days(1, 32),
    {"from_date": "9999-12-31", "to_date": "9999-12-31"},
    {"from_date": "0001-01-01", "to_date": "0001-01-01"},
]


@pytest.fixture
def schedule(client, tenant):
    def get(**params):
        response = client.get(f"{tenant.doctor_url}/slots", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    return get


@pytest.fixture
def bookings(client, tenant):
    def get(**params):
        response = client.get(f"{tenant.url}/bookings", params=params)
        assert response.status_code == 200, response.text
        return [booking["booking_id"] for booking in response.json()]

    return get


@pytest.fixture
def book(db, tenant, make_slot):
    def make(start, doctor_id=tenant.doctor_id, status="confirmed"):
        booking = Booking(
            clinic_id=tenant.clinic_id,
            doctor_id=doctor_id,
            slot_id=None,
            start_ts=start,
            end_ts=start + timedelta(minutes=30),
            patient_name="Asha",
            patient_phone="+919876543210",
            language="en",
            status=status,
        )
        if status == "confirmed":
            slot = make_slot(start=start, status="booked")
            if doctor_id != tenant.doctor_id:
                slot.doctor_id = doctor_id
                db.flush()
            booking.slot_id = slot.id
        db.add(booking)
        db.commit()
        return str(booking.booking_id)

    return make


def test_the_schedule_shows_every_status(schedule, make_slot):
    wanted = {
        str(make_slot(start=ist(1, 9)).id): "available",
        str(make_slot(start=ist(1, 10), **held("a")).id): "held",
        str(make_slot(start=ist(1, 11), **held("b", expires_in=-1)).id): "available",
        str(make_slot(start=ist(1, 12), status="booked").id): "booked",
        str(make_slot(start=ist(1, 13), status="blocked").id): "blocked",
    }
    found = schedule(**days(1))
    assert {slot["id"]: slot["status"] for slot in found["slots"]} == wanted
    assert found["slots"][0]["start_ts"].endswith("T09:00:00+05:30")
    assert found["blocked_dates"] == []


def test_the_schedule_includes_slots_that_have_started(schedule, make_slot):
    slot = make_slot(start=datetime.now(UTC) - timedelta(minutes=5))
    assert [found["id"] for found in schedule(**days(-1, 0))["slots"]] == [str(slot.id)]


def test_schedule_dates_use_the_clinic_timezone(schedule, make_slot):
    early, late = make_slot(start=ist(2, 0, 30)), make_slot(start=ist(2, 23))
    make_slot(start=ist(3, 0))
    assert [slot["id"] for slot in schedule(**days(2))["slots"]] == [str(early.id), str(late.id)]


def test_a_blocked_day_is_a_date_and_not_filler_slots(client, tenant, schedule, make_slot):
    slot = make_slot(start=ist(2, 10))
    by_hand = make_slot(start=ist(3, 10), status="blocked")
    client.post(f"{tenant.doctor_url}/block-day", json={"date": day(2)})
    found = schedule(**days(1, 4))
    assert found["blocked_dates"] == [day(2)]
    assert [(slot["id"], slot["status"]) for slot in found["slots"]] == [
        (str(slot.id), "blocked"),
        (str(by_hand.id), "blocked"),
    ]
    client.post(f"{tenant.doctor_url}/unblock-day", json={"date": day(2)})
    found = schedule(**days(1, 4))
    assert found["blocked_dates"] == []
    assert [slot["status"] for slot in found["slots"]] == ["available", "blocked"]


def test_the_schedule_of_another_clinics_doctor_is_missing(client, tenant, other_tenant):
    url = f"{tenant.url}/doctors/{other_tenant.doctor_id}/slots"
    assert client.get(url, params=days(1)).status_code == 404


def test_clinic_bookings_cover_every_doctor_in_order(db, tenant, bookings, book):
    second = Doctor(clinic_id=tenant.clinic_id, name="Dr. Second")
    db.add(second)
    db.commit()
    late, early = book(ist(1, 12)), book(ist(1, 9), doctor_id=second.id)
    cancelled = book(ist(2, 9), status="cancelled")
    assert bookings(**days(1, 2)) == [early, late, cancelled]
    assert bookings(**days(1, 2), doctor_id=str(second.id)) == [early]
    assert bookings(**days(1, 2), status="cancelled") == [cancelled]
    assert bookings(**days(1, 2), status="confirmed") == [early, late]


def test_clinic_booking_dates_use_the_clinic_timezone(bookings, book):
    book(ist(1, 23, 30))
    first, last = book(ist(2, 0, 30)), book(ist(2, 23))
    book(ist(3, 0))
    assert bookings(**days(2)) == [first, last]


def test_clinic_bookings_are_tenant_scoped(client, tenant, other_tenant, book):
    book(ist(1, 9))
    assert client.get(f"{other_tenant.url}/bookings", params=days(1)).json() == []
    for doctor_id in (tenant.doctor_id, uuid.uuid4()):
        params = days(1) | {"doctor_id": str(doctor_id)}
        assert client.get(f"{other_tenant.url}/bookings", params=params).status_code == 404


@pytest.mark.parametrize("params", BAD_RANGES)
def test_a_range_of_1_to_31_days_is_required(client, tenant, params):
    for url in (f"{tenant.url}/bookings", f"{tenant.doctor_url}/slots"):
        assert client.get(url, params=params).status_code == 422


def test_31_days_is_allowed(schedule, bookings):
    assert schedule(**days(1, 31)) == {"slots": [], "blocked_dates": []}
    assert bookings(**days(1, 31)) == []
