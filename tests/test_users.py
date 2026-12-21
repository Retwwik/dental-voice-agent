import pytest
from sqlalchemy import select

from app.models import User

EMAIL, PASSWORD = "asha@alpha.example", "correct horse battery"


def create(client, tenant, **fields):
    body = {"email": EMAIL, "password": PASSWORD} | fields
    return client.post(f"{tenant.url}/users", json=body)


def login(client):
    return client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})


def works(client, tenant, tokens):
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    return client.get(f"{tenant.url}/slots", headers=headers).status_code == 200


def test_owner_creates_staff_who_can_log_in(client, db, tenant):
    created = create(client, tenant, email="Asha@Alpha.example", doctor_id=str(tenant.doctor_id))
    assert created.status_code == 201
    user = created.json()
    assert (user["email"], user["role"], user["is_active"]) == (EMAIL, "staff", True)
    assert user["doctor_id"] == str(tenant.doctor_id)
    assert "password" not in created.text
    assert user in client.get(f"{tenant.url}/users").json()
    assert works(client, tenant, login(client).json())


def test_the_role_cannot_be_chosen(client, tenant):
    assert create(client, tenant, role="owner").json()["role"] == "staff"


def test_emails_are_unique_across_clinics(client, tenant, other_tenant):
    assert create(client, tenant).status_code == 201
    assert create(client, other_tenant).status_code == 409


@pytest.mark.parametrize(
    "bad", [{"password": "elevenchars"}, {"email": "nobody"}, {"email": "a b@c.example"}], ids=str
)
def test_bad_details_are_rejected(client, tenant, bad):
    assert create(client, tenant, **bad).status_code == 422


def test_another_clinics_doctor_cannot_be_linked(client, tenant, other_tenant):
    assert create(client, tenant, doctor_id=str(other_tenant.doctor_id)).status_code == 404


def test_deactivating_ends_sessions_for_good(client, tenant):
    url = f"{tenant.url}/users/{create(client, tenant).json()['id']}"
    old = login(client).json()
    assert client.patch(url, json={"is_active": False}).json()["is_active"] is False
    assert not works(client, tenant, old)
    assert login(client).status_code == 401
    assert client.patch(url, json={"is_active": True}).json()["is_active"] is True
    assert not works(client, tenant, old)  # reactivating does not revive it
    refresh = {"refresh_token": old["refresh_token"]}
    assert client.post("/auth/refresh", json=refresh).status_code == 401
    assert works(client, tenant, login(client).json())


def test_deleting_ends_sessions_even_if_the_email_is_reused(client, tenant):
    url = f"{tenant.url}/users/{create(client, tenant).json()['id']}"
    old = login(client).json()
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404
    assert create(client, tenant).status_code == 201
    assert not works(client, tenant, old)


def test_owners_cannot_be_changed_or_removed(client, db, tenant):
    url = f"{tenant.url}/users/{tenant.owner_id}"
    assert client.patch(url, json={"is_active": False}).status_code == 409
    assert client.delete(url).status_code == 409
    assert db.scalar(select(User.is_active).where(User.id == tenant.owner_id))
