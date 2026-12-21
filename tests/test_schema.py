from datetime import timedelta

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app import seed
from app.models import Base, Booking, Clinic, Doctor, Slot


def booking(owner, slot, **overrides):
    fields = {
        "clinic_id": owner.clinic_id,
        "doctor_id": owner.doctor_id,
        "slot_id": slot.id,
        "start_ts": slot.start_ts,
        "end_ts": slot.end_ts,
        "patient_name": "Asha",
        "patient_phone": "+919876543210",
        "language": "en",
    }
    return Booking(**fields | overrides)


def rejects(db, row, constraint):
    db.add(row)
    with pytest.raises(IntegrityError, match=constraint):
        db.flush()
    db.rollback()


def test_migrations_match_the_models(db):
    assert compare_metadata(MigrationContext.configure(db.connection()), Base.metadata) == []


def test_existing_bookings_get_the_times_of_their_slots(db, tenant, make_slot):
    booked, reopened = make_slot(status="booked"), make_slot()
    db.add_all([booking(tenant, booked), booking(tenant, reopened, status="cancelled")])
    db.commit()
    config = Config("alembic.ini")
    try:
        command.downgrade(config, "0003")
        assert "start_ts" not in db.execute(text("SELECT * FROM bookings")).keys()
        db.rollback()
    finally:
        command.upgrade(config, "head")
    times = select(Booking.slot_id, Booking.start_ts, Booking.end_ts)
    assert set(map(tuple, db.execute(times))) == {
        (slot.id, slot.start_ts, slot.end_ts) for slot in (booked, reopened)
    }


def test_bookings_hold_only_the_agreed_columns():
    assert set(Booking.__table__.columns.keys()) == {
        "booking_id",
        "clinic_id",
        "doctor_id",
        "slot_id",
        "start_ts",
        "end_ts",
        "patient_name",
        "patient_phone",
        "status",
        "language",
        "created_at",
    }


def test_every_table_is_tenant_scoped():
    for table in Base.metadata.sorted_tables:
        # A failed login may not belong to any clinic.
        if table.name not in ("clinics", "login_attempts"):
            assert not table.c.clinic_id.nullable


def test_overlapping_slots_are_rejected(db, tenant, make_slot):
    slot = make_slot()
    overlapping = Slot(
        clinic_id=tenant.clinic_id,
        doctor_id=tenant.doctor_id,
        start_ts=slot.start_ts + timedelta(minutes=10),
        end_ts=slot.end_ts + timedelta(minutes=10),
    )
    rejects(db, overlapping, "ex_slots_no_overlap")


def test_slot_cannot_reference_another_clinics_doctor(db, tenant, other_tenant, make_slot):
    slot = make_slot()
    row = Slot(
        clinic_id=other_tenant.clinic_id,
        doctor_id=tenant.doctor_id,
        start_ts=slot.end_ts,
        end_ts=slot.end_ts + timedelta(minutes=30),
    )
    rejects(db, row, "fk_slots_doctor")


def test_booking_cannot_reference_another_clinics_slot(db, other_tenant, make_slot):
    rejects(db, booking(other_tenant, make_slot()), "fk_bookings_slot")


def test_only_one_confirmed_booking_per_slot(db, tenant, make_slot):
    slot = make_slot()
    db.add_all([booking(tenant, slot), booking(tenant, slot, status="cancelled")])
    db.commit()
    rejects(db, booking(tenant, slot), "uq_bookings_one_confirmed_per_slot")


def test_only_a_cancelled_booking_can_lose_its_slot(db, tenant, make_slot):
    slot = make_slot()
    db.add(booking(tenant, slot, slot_id=None, status="cancelled"))
    db.commit()
    rejects(db, booking(tenant, slot, slot_id=None), "ck_bookings_confirmed_slot")


def test_a_booking_without_a_slot_still_needs_its_own_clinics_doctor(
    db, tenant, other_tenant, make_slot
):
    fields = {"slot_id": None, "status": "cancelled", "doctor_id": other_tenant.doctor_id}
    rejects(db, booking(tenant, make_slot(), **fields), "fk_bookings_doctor")


def test_database_rejects_non_e164_phone(db, tenant, make_slot):
    rejects(db, booking(tenant, make_slot(), patient_phone="9876543210"), "ck_bookings_phone_e164")


def test_seed_is_repeatable(db):
    seed.main()
    seed.main()
    assert len(db.scalars(select(Clinic)).all()) == 1
    assert len(db.scalars(select(Doctor)).all()) == 2
