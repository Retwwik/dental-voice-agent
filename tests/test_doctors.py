from helpers import held, ist
from sqlalchemy import select
from test_bookings import cancel, confirm

from app.models import AvailabilityRule, Slot, User


def test_doctor_crud(client, tenant):
    url = f"{tenant.url}/doctors"
    created = client.post(url, json={"name": "  Dr. Rao "})
    assert created.status_code == 201
    doctor = created.json()
    assert doctor["name"] == "Dr. Rao"
    assert client.get(f"{url}/{doctor['id']}").json() == doctor
    assert [d["name"] for d in client.get(url).json()] == ["Dr. Alpha", "Dr. Rao"]
    renamed = client.patch(f"{url}/{doctor['id']}", json={"name": "Dr. S. Rao"})
    assert renamed.json() == doctor | {"name": "Dr. S. Rao"}
    assert client.patch(f"{url}/{doctor['id']}", json={"name": ""}).status_code == 422
    assert client.delete(f"{url}/{doctor['id']}").status_code == 204
    assert client.get(f"{url}/{doctor['id']}").status_code == 404


def test_deleting_a_doctor_removes_their_schedule_but_not_their_login(
    client, db, tenant, make_slot
):
    make_slot()
    make_slot(**held(expires_in=-1))
    rule = {"weekday": 1, "start_time": "09:00", "end_time": "10:00", "slot_minutes": 30}
    client.post(f"{tenant.doctor_url}/rules", json=rule)
    user = db.get(User, tenant.owner_id)
    user.doctor_id = tenant.doctor_id
    db.commit()
    assert client.delete(tenant.doctor_url).status_code == 204
    assert db.scalars(select(Slot)).all() == []
    assert db.scalars(select(AvailabilityRule)).all() == []
    db.refresh(user)
    assert user.doctor_id is None


def test_a_doctor_with_bookings_or_a_live_hold_is_kept(client, db, tenant, make_slot):
    slot = make_slot(**held())
    assert client.delete(tenant.doctor_url).status_code == 409
    booking = confirm(client, tenant, slot, hold_token=str(slot.hold_token)).json()
    cancel(client, tenant, booking)
    assert client.delete(tenant.doctor_url).status_code == 409  # history counts too
    assert client.get(tenant.doctor_url).status_code == 200
    db.rollback()
    assert len(db.scalars(select(Slot)).all()) == 1


def test_a_new_doctor_can_take_bookings(client, tenant):
    doctor = client.post(f"{tenant.url}/doctors", json={"name": "Dr. Rao"}).json()
    body = {"start_ts": ist(1, 9).isoformat(), "end_ts": ist(1, 10).isoformat()}
    url = f"{tenant.url}/doctors/{doctor['id']}/slots"
    assert client.post(url, json=body).status_code == 201
