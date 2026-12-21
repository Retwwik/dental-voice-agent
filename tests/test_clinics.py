from datetime import UTC, datetime, timedelta

import pytest


def test_settings_can_be_read_and_changed(client, tenant):
    before = client.get(tenant.url).json()
    assert before == {
        "id": str(tenant.clinic_id),
        "name": "Alpha",
        "agent_name": "Assistant",
        "languages": ["en"],
        "timezone": "Asia/Kolkata",
        "max_concurrent_calls": 1,
        "slot_window_weeks": 8,
        "doctors": [{"id": str(tenant.doctor_id), "name": "Dr. Alpha"}],
    }
    changes = {
        "name": "Alpha Dental",
        "agent_name": "Mira",
        "languages": ["hi", "en-IN"],
        "timezone": "Asia/Dubai",
        "max_concurrent_calls": 3,
        "slot_window_weeks": 4,
    }
    assert client.patch(tenant.url, json=changes).json() == before | changes
    assert client.patch(tenant.url, json={}).json() == before | changes
    assert client.get(tenant.url).json() == before | changes


@pytest.mark.parametrize(
    "bad",
    [
        {"name": " "},
        {"languages": []},
        {"languages": ["english"]},
        {"languages": ["en", "en"]},
        {"timezone": "Mars/Olympus"},
        {"max_concurrent_calls": 0},
        {"max_concurrent_calls": 101},
        {"slot_window_weeks": 0},
        {"slot_window_weeks": 27},
    ],
    ids=str,
)
def test_bad_settings_are_rejected(client, tenant, bad):
    before = client.get(tenant.url).json()
    assert client.patch(tenant.url, json=bad).status_code == 422
    assert client.get(tenant.url).json() == before


def test_timezone_is_fixed_while_slots_are_to_come(client, tenant, make_slot):
    make_slot(start=datetime.now(UTC) - timedelta(days=1))
    assert client.patch(tenant.url, json={"timezone": "Asia/Dubai"}).status_code == 200
    make_slot()
    assert client.patch(tenant.url, json={"timezone": "Asia/Kolkata"}).status_code == 409
    same = {"timezone": "Asia/Dubai", "name": "Still editable"}
    assert client.patch(tenant.url, json=same).json()["name"] == "Still editable"
