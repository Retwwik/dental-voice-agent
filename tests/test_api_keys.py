from sqlalchemy import select

from app.models import ApiKey
from app.security import digest

PATIENT = {"patient_name": "Asha", "patient_phone": "+919876543210"}


def test_a_key_is_shown_once_and_stored_hashed(client, db, tenant):
    created = client.post(f"{tenant.url}/api-keys", json={"name": "Voice agent"})
    assert created.status_code == 201
    assert created.headers["cache-control"] == "no-store"
    key = created.json().pop("key")
    listed = client.get(f"{tenant.url}/api-keys")
    assert listed.json() == [{k: v for k, v in created.json().items() if k != "key"}]
    assert key not in listed.text
    assert db.scalar(select(ApiKey.key_hash)) == digest(key)


def test_an_agent_can_run_a_whole_call_until_its_key_is_revoked(
    client, anonymous, tenant, make_slot
):
    make_slot()
    created = client.post(f"{tenant.url}/api-keys", json={"name": "Voice agent"}).json()
    headers = {"X-API-Key": created["key"]}

    def agent(method, path, body=None):
        return anonymous.request(method, f"{tenant.url}{path}", json=body, headers=headers)

    assert agent("GET", "").json()["doctors"][0]["name"] == "Dr. Alpha"
    slot = agent("GET", "/slots").json()[0]
    hold = agent("POST", f"/slots/{slot['id']}/hold", {"call_id": "call-1"}).json()
    body = PATIENT | {"slot_id": slot["id"], "hold_token": hold["hold_token"]}
    booking = agent("POST", "/bookings", body)
    assert booking.status_code == 201
    cancelled = agent("POST", f"/bookings/{booking.json()['booking_id']}/cancel")
    assert cancelled.json()["status"] == "cancelled"

    revoke = f"{tenant.url}/api-keys/{created['id']}/revoke"
    first = client.post(revoke).json()
    assert first["revoked_at"] is not None and first["last_used_at"] is not None
    assert client.post(revoke).json() == first
    assert agent("GET", "/slots").status_code == 401
