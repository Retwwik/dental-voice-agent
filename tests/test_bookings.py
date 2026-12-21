import uuid
from datetime import UTC, datetime, timedelta

import pytest
from helpers import held, ist


def hold(client, tenant, slot, call_id="call-1"):
    return client.post(f"{tenant.url}/slots/{slot.id}/hold", json={"call_id": call_id})


def confirm(client, tenant, slot, **fields):
    body = {"slot_id": str(slot.id), "patient_name": "Asha", "patient_phone": "+919876543210"}
    return client.post(f"{tenant.url}/bookings", json=body | fields)


def cancel(client, tenant, booking):
    return client.post(f"{tenant.url}/bookings/{booking['booking_id']}/cancel")


def status(db, slot):
    db.rollback()
    db.refresh(slot)
    return slot.status


def test_hold_then_confirm(client, db, tenant, make_slot):
    slot = make_slot()
    response = hold(client, tenant, slot)
    assert response.status_code == 200
    expires = datetime.fromisoformat(response.json()["hold_expires_at"])
    assert timedelta(seconds=110) < expires - datetime.now(UTC) < timedelta(seconds=130)
    assert status(db, slot) == "held"

    token = response.json()["hold_token"]
    booked = confirm(client, tenant, slot, hold_token=token, language="hi")
    assert booked.status_code == 201
    assert (booked.json()["status"], booked.json()["language"]) == ("confirmed", "hi")
    assert status(db, slot) == "booked"


def test_a_live_hold_keeps_others_out(client, tenant, make_slot):
    slot = make_slot(**held("call-1"))
    assert hold(client, tenant, slot, "call-2").status_code == 409
    assert confirm(client, tenant, slot).status_code == 409
    assert confirm(client, tenant, slot, hold_token=str(uuid.uuid4())).status_code == 409


def test_an_expired_hold_is_open_to_others(client, tenant, make_slot):
    assert hold(client, tenant, make_slot(**held(expires_in=-1)), "call-2").status_code == 200
    assert confirm(client, tenant, make_slot(**held(expires_in=-1))).status_code == 201


def test_an_old_token_fails_once_someone_else_holds_the_slot(client, tenant, make_slot):
    slot = make_slot(**held("call-1", expires_in=-1))
    old_token = str(slot.hold_token)
    assert hold(client, tenant, slot, "call-2").status_code == 200
    assert confirm(client, tenant, slot, hold_token=old_token).status_code == 409


def test_a_call_has_one_hold_which_moves(client, db, tenant, make_slot):
    first, second = make_slot(), make_slot()
    hold(client, tenant, first)
    assert hold(client, tenant, second).status_code == 200
    assert (status(db, first), status(db, second)) == ("available", "held")


def test_a_failed_move_keeps_the_previous_hold(client, db, tenant, make_slot):
    mine, taken = make_slot(), make_slot(status="booked")
    token = hold(client, tenant, mine).json()["hold_token"]
    assert hold(client, tenant, taken).status_code == 409
    assert status(db, mine) == "held"
    assert confirm(client, tenant, mine, hold_token=token).status_code == 201


def test_holding_again_does_not_extend_the_hold(client, tenant, make_slot):
    slot = make_slot(**held(expires_in=30))
    again = hold(client, tenant, slot).json()
    assert again["hold_token"] == str(slot.hold_token)
    assert datetime.fromisoformat(again["hold_expires_at"]) == slot.hold_expires_at


def test_a_call_can_retake_its_own_expired_hold(client, tenant, make_slot):
    slot = make_slot(**held(expires_in=-1))
    again = hold(client, tenant, slot)
    assert again.status_code == 200
    assert again.json()["hold_token"] != str(slot.hold_token)


def test_the_same_call_id_in_two_clinics_is_independent(
    client, db, tenant, other_tenant, make_slot
):
    mine, theirs = make_slot(), make_slot(owner=other_tenant)
    hold(client, tenant, mine)
    assert hold(client, other_tenant, theirs).status_code == 200
    assert (status(db, mine), status(db, theirs)) == ("held", "held")


def test_confirm_is_idempotent_per_token(client, tenant, make_slot):
    slot = make_slot()
    token = hold(client, tenant, slot).json()["hold_token"]
    first = confirm(client, tenant, slot, hold_token=token)
    retry = confirm(client, tenant, slot, hold_token=token)
    assert (first.status_code, retry.status_code) == (201, 200)
    assert retry.json() == first.json()
    assert confirm(client, tenant, slot, hold_token=str(uuid.uuid4())).status_code == 409
    assert confirm(client, tenant, slot).status_code == 409


@pytest.mark.parametrize(
    "changed", [{"patient_name": "Ravi"}, {"patient_phone": "+919876543211"}]
)
def test_a_retry_for_a_different_patient_conflicts(client, tenant, make_slot, changed):
    slot = make_slot(**held())
    token = str(slot.hold_token)
    first = confirm(client, tenant, slot, hold_token=token)
    assert first.status_code == 201

    retry = confirm(client, tenant, slot, hold_token=token, **changed)
    assert retry.status_code == 409
    assert "different patient_name or patient_phone" in retry.json()["detail"]
    # The original booking is untouched and can still be retried.
    again = confirm(client, tenant, slot, hold_token=token)
    assert (again.status_code, again.json()) == (200, first.json())


def test_cancel_reopens_and_old_token_is_dead(client, db, tenant, make_slot):
    slot = make_slot()
    token = hold(client, tenant, slot).json()["hold_token"]
    booking = confirm(client, tenant, slot, hold_token=token).json()
    assert cancel(client, tenant, booking).json()["status"] == "cancelled"
    assert status(db, slot) == "available"

    rebooked = confirm(client, tenant, slot)
    assert rebooked.status_code == 201
    assert confirm(client, tenant, slot, hold_token=token).status_code == 409
    # Repeating the old cancel must not free the new patient's slot.
    assert cancel(client, tenant, booking).status_code == 200
    assert status(db, slot) == "booked"


def test_cancelling_on_a_blocked_day_does_not_reopen_it(client, db, tenant, make_slot):
    slot = make_slot(start=ist(1, 10))
    booking = confirm(client, tenant, slot).json()
    day = {"date": ist(1, 0).date().isoformat()}
    client.post(f"{tenant.doctor_url}/block-day", json=day)
    cancel(client, tenant, booking)
    assert status(db, slot) == "blocked"


def test_a_slot_with_booking_history_cannot_be_deleted(client, tenant, make_slot):
    slot = make_slot()
    cancel(client, tenant, confirm(client, tenant, slot).json())
    assert client.delete(f"{tenant.url}/slots/{slot.id}").status_code == 409


@pytest.mark.parametrize("phone", ["+14155552671", "+911234567"])
def test_e164_phones_are_accepted(client, tenant, make_slot, phone):
    assert confirm(client, tenant, make_slot(), patient_phone=phone).status_code == 201


@pytest.mark.parametrize(
    "phone",
    [
        "9876543210",
        "+0919876543210",
        "+91 98765 43210",
        "+91-9876543210",
        "+1234567890123456",
        "+91",
        "+९१९८७६५४३२१०",
        "+919876543210\n",
        "",
    ],
)
def test_other_phones_are_rejected(client, db, tenant, make_slot, phone):
    slot = make_slot()
    assert confirm(client, tenant, slot, patient_phone=phone).status_code == 422
    assert status(db, slot) == "available"


@pytest.mark.parametrize(
    "fields", [{"patient_name": "  "}, {"patient_name": "A\x00"}, {"language": "Hindi"}]
)
def test_bad_details_are_rejected(client, tenant, make_slot, fields):
    assert confirm(client, tenant, make_slot(), **fields).status_code == 422


def test_started_and_blocked_slots_cannot_be_taken(client, tenant, make_slot):
    started = make_slot(start=datetime.now(UTC) - timedelta(minutes=1))
    for slot in (started, make_slot(status="blocked")):
        assert hold(client, tenant, slot).status_code == 409
        assert confirm(client, tenant, slot).status_code == 409


def test_doctor_booking_list_filters(client, tenant, make_slot):
    early = confirm(client, tenant, make_slot(start=ist(1, 10))).json()
    late = confirm(client, tenant, make_slot(start=ist(3, 10))).json()
    late = cancel(client, tenant, late).json()
    url, day = f"{tenant.doctor_url}/bookings", ist(3, 0).date().isoformat()
    assert client.get(url).json() == [early, late]
    assert client.get(url, params={"from_date": day, "to_date": day}).json() == [late]
    assert client.get(url, params={"status": "confirmed"}).json() == [early]


def test_moving_a_slot_does_not_change_its_past_bookings(client, tenant, make_slot):
    slot = make_slot(start=ist(1, 10))
    old = cancel(client, tenant, confirm(client, tenant, slot).json()).json()
    moved = {"start_ts": ist(3, 12).isoformat(), "end_ts": ist(3, 13).isoformat()}
    assert client.patch(f"{tenant.url}/slots/{slot.id}", json=moved).status_code == 200
    new = confirm(client, tenant, slot).json()
    assert old["start_ts"].endswith("T10:00:00+05:30")
    assert (new["start_ts"], new["end_ts"]) == (moved["start_ts"], moved["end_ts"])

    url, day = f"{tenant.doctor_url}/bookings", ist(1, 0).date().isoformat()
    assert client.get(url).json() == [old, new]
    assert client.get(url, params={"from_date": day, "to_date": day}).json() == [old]
    assert cancel(client, tenant, old).json() == old


def test_bookings_are_tenant_scoped(client, db, tenant, other_tenant, make_slot):
    slot = make_slot()
    assert hold(client, other_tenant, slot).status_code == 404
    assert confirm(client, other_tenant, slot).status_code == 404
    booking = confirm(client, tenant, slot).json()
    assert cancel(client, other_tenant, booking).status_code == 404
    assert status(db, slot) == "booked"
    url = f"{other_tenant.url}/doctors/{tenant.doctor_id}/bookings"
    assert client.get(url).status_code == 404
    assert client.get(f"{other_tenant.doctor_url}/bookings").json() == []
