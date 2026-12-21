from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from helpers import IST, ist
from sqlalchemy import select

from app.models import AvailabilityRule, Slot
from app.rules import slot_times


def add_rule(client, tenant, day, start="09:00", end="11:00", minutes=30):
    body = {
        "weekday": day.weekday(),
        "start_time": start,
        "end_time": end,
        "slot_minutes": minutes,
    }
    return client.post(f"{tenant.doctor_url}/rules", json=body)


def insert_rule(db, tenant, day, start="09:00", end="11:00", minutes=30):
    """A rule for which no slots have been generated yet."""
    rule = AvailabilityRule(
        clinic_id=tenant.clinic_id,
        doctor_id=tenant.doctor_id,
        weekday=day.weekday(),
        start_time=time.fromisoformat(start),
        end_time=time.fromisoformat(end),
        slot_minutes=minutes,
    )
    db.add(rule)
    db.commit()
    return rule


def generate(client, tenant, first, last):
    body = {"from_date": first.isoformat(), "to_date": last.isoformat()}
    return client.post(f"{tenant.doctor_url}/slots/generate", json=body)


def starts(db):
    db.rollback()
    found = db.scalars(select(Slot.start_ts).order_by(Slot.start_ts))
    return [start.astimezone(IST).strftime("%H:%M") for start in found]


def test_rule_crud(client, tenant):
    rule = add_rule(client, tenant, ist(1, 0)).json()
    url = f"{tenant.doctor_url}/rules/{rule['id']}"
    assert client.get(f"{tenant.doctor_url}/rules").json() == [rule]
    assert client.patch(url, json={"slot_minutes": 20}).json() == rule | {"slot_minutes": 20}
    assert client.patch(url, json={"end_time": "08:00"}).status_code == 422
    assert client.delete(url).status_code == 204
    assert client.get(f"{tenant.doctor_url}/rules").json() == []


@pytest.mark.parametrize(
    "fields",
    [{"start": "11:00"}, {"minutes": 0}, {"start": "09:00+05:30", "end": "11:00+05:30"}],
)
def test_bad_rules_are_rejected(client, tenant, fields):
    assert add_rule(client, tenant, ist(1, 0), **fields).status_code == 422


def test_generates_whole_slots_in_local_time_each_week(client, db, tenant):
    day = ist(1, 0).date()
    insert_rule(db, tenant, day, "09:00", "10:45")
    response = generate(client, tenant, day, day + timedelta(days=7))
    assert response.json() == {"created": 6}
    assert starts(db) == ["09:00", "09:30", "10:00"] * 2


def test_generation_is_repeatable_and_keeps_custom_slots(client, db, tenant, make_slot):
    day = ist(1, 0).date()
    make_slot(start=ist(1, 9, 40), minutes=10)
    insert_rule(db, tenant, day)
    assert generate(client, tenant, day, day).json() == {"created": 3}
    assert generate(client, tenant, day, day).json() == {"created": 0}
    assert starts(db) == ["09:00", "09:40", "10:00", "10:30"]


def test_past_times_are_not_generated(client, db, tenant):
    day = ist(-1, 0).date()
    insert_rule(db, tenant, day)
    assert generate(client, tenant, day, day).json() == {"created": 0}


def test_range_is_limited(client, tenant):
    day = ist(1, 0).date()
    assert generate(client, tenant, day, day - timedelta(days=1)).status_code == 422
    assert generate(client, tenant, day, day + timedelta(days=92)).status_code == 422


def test_large_generation(client, db, tenant):
    day = ist(1, 0).date()
    for offset in range(7):
        insert_rule(db, tenant, day + timedelta(days=offset), "00:00", "23:55", 5)
    created = generate(client, tenant, day, day + timedelta(days=91)).json()["created"]
    assert created == 92 * 287


def test_slot_length_is_kept_across_a_clock_change():
    rule = AvailabilityRule(start_time=time(0), end_time=time(4), slot_minutes=60)
    times = slot_times(rule, date(2026, 3, 8), ZoneInfo("America/New_York"))
    assert all(end - start == timedelta(hours=1) for start, end in times)
    assert times[0][0] == datetime(2026, 3, 8, 0, tzinfo=ZoneInfo("America/New_York"))


def test_rules_are_tenant_scoped(client, tenant, other_tenant):
    rule = add_rule(client, tenant, ist(1, 0)).json()
    base = f"{other_tenant.url}/doctors/{tenant.doctor_id}"
    day = ist(1, 0).date().isoformat()
    assert client.get(f"{base}/rules").status_code == 404
    body = {"from_date": day, "to_date": day}
    assert client.post(f"{base}/slots/generate", json=body).status_code == 404
    for url in (base, other_tenant.doctor_url):
        assert client.delete(f"{url}/rules/{rule['id']}").status_code == 404
