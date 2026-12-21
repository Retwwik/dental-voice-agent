from datetime import UTC, datetime, timedelta

import pytest
from helpers import held, ist


def create(client, tenant, start, minutes=30):
    body = {
        "start_ts": start.isoformat(),
        "end_ts": (start + timedelta(minutes=minutes)).isoformat(),
    }
    return client.post(f"{tenant.doctor_url}/slots", json=body)


def listed(client, tenant, **params):
    response = client.get(f"{tenant.url}/slots", params=params)
    assert response.status_code == 200
    return [slot["id"] for slot in response.json()]


def test_create_slot_at_a_custom_time(client, tenant):
    response = create(client, tenant, ist(1, 12, 20), minutes=25)
    assert response.status_code == 201
    slot = response.json()
    assert slot["start_ts"].endswith("T12:20:00+05:30")
    assert slot["end_ts"].endswith("T12:45:00+05:30")
    assert slot["status"] == "available"
    assert listed(client, tenant) == [slot["id"]]


def test_overlap_conflicts_but_adjacent_is_fine(client, tenant):
    assert create(client, tenant, ist(1, 12, 20)).status_code == 201
    assert create(client, tenant, ist(1, 12, 30)).status_code == 409
    assert create(client, tenant, ist(1, 12, 50)).status_code == 201


def test_create_rejects_bad_times(client, tenant):
    assert create(client, tenant, ist(-1, 12)).status_code == 422
    assert create(client, tenant, ist(1, 12), minutes=0).status_code == 422
    naive = {"start_ts": "2099-01-01T12:20:00", "end_ts": "2099-01-01T12:40:00"}
    assert client.post(f"{tenant.doctor_url}/slots", json=naive).status_code == 422


def test_list_shows_only_open_future_slots(client, tenant, make_slot):
    available = make_slot()
    expired = make_slot(**held("a", expires_in=-1))
    make_slot(**held("b"))
    make_slot(status="booked")
    make_slot(status="blocked")
    make_slot(start=datetime.now(UTC) - timedelta(minutes=5))
    assert listed(client, tenant) == [str(available.id), str(expired.id)]


def test_list_dates_use_the_clinic_timezone(client, tenant, make_slot):
    # 00:30 IST is still the previous day in UTC.
    early = make_slot(start=ist(2, 0, 30))
    late = make_slot(start=ist(2, 23, 0))
    make_slot(start=ist(3, 0, 0))
    day = ist(2, 0).date().isoformat()
    assert listed(client, tenant, from_date=day, to_date=day) == [str(early.id), str(late.id)]


def test_edit_moves_blocks_and_reopens(client, tenant, make_slot):
    url = f"{tenant.url}/slots/{make_slot(start=ist(1, 10)).id}"
    end = ist(1, 12, 40).isoformat()
    moved = client.patch(url, json={"start_ts": ist(1, 12, 20).isoformat(), "end_ts": end})
    assert moved.status_code == 200
    assert moved.json()["start_ts"].endswith("T12:20:00+05:30")
    assert client.patch(url, json={"status": "blocked"}).json()["status"] == "blocked"
    assert listed(client, tenant) == []
    assert client.patch(url, json={"status": "available"}).json()["status"] == "available"


def test_edit_rejects_overlap_and_reversed_times(client, tenant, make_slot):
    make_slot(start=ist(1, 10))
    url = f"{tenant.url}/slots/{make_slot(start=ist(1, 11)).id}"
    assert client.patch(url, json={"start_ts": ist(1, 10, 15).isoformat()}).status_code == 409
    assert client.patch(url, json={"end_ts": ist(1, 10, 45).isoformat()}).status_code == 422


@pytest.mark.parametrize("fields", [held(expires_in=3600), {"status": "booked"}])
def test_held_and_booked_slots_cannot_be_edited_or_deleted(client, tenant, make_slot, fields):
    url = f"{tenant.url}/slots/{make_slot(**fields).id}"
    assert client.patch(url, json={"status": "blocked"}).status_code == 409
    assert client.delete(url).status_code == 409


def test_editing_an_expired_hold_clears_it(client, db, tenant, make_slot):
    slot = make_slot(**held(expires_in=-1))
    response = client.patch(f"{tenant.url}/slots/{slot.id}", json={})
    assert response.json()["status"] == "available"
    db.refresh(slot)
    assert (slot.status, slot.hold_token, slot.held_by_call_id) == ("available", None, None)


def test_delete_slot(client, tenant, make_slot):
    url = f"{tenant.url}/slots/{make_slot().id}"
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404


def test_other_clinics_cannot_see_or_change_slots(client, tenant, other_tenant, make_slot):
    slot = make_slot()
    url = f"{other_tenant.url}/slots/{slot.id}"
    assert listed(client, other_tenant) == []
    assert client.patch(url, json={"status": "blocked"}).status_code == 404
    assert client.delete(url).status_code == 404
    foreign = f"{other_tenant.url}/doctors/{tenant.doctor_id}/slots"
    body = {"start_ts": ist(1, 9).isoformat(), "end_ts": ist(1, 10).isoformat()}
    assert client.post(foreign, json=body).status_code == 404
    params = {"doctor_id": str(tenant.doctor_id)}
    assert client.get(f"{other_tenant.url}/slots", params=params).status_code == 404
