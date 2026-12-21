"""Row-level security, tested with plain SQL as the API's role and no application filters."""

import uuid

import pytest
from sqlalchemy import create_engine, insert, select, text, update
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app import db as app_db
from app.config import UnsafeSettings
from app.db import SessionLocal, engine, owner_engine, use_clinic
from app.models import (
    ApiKey,
    AvailabilityRule,
    Base,
    Booking,
    CallLog,
    Clinic,
    Doctor,
    RefreshToken,
    Slot,
    User,
)

TENANT_TABLES = [t for t in Base.metadata.sorted_tables if t.name != "login_attempts"]


def clinic_column(table):
    return table.c.id if table.name == "clinics" else table.c.clinic_id


@pytest.fixture
def full_tenants(db, tenant, other_tenant, make_slot):
    """Both clinics have a row in every table."""
    for owner in (tenant, other_tenant):
        ids = {"clinic_id": owner.clinic_id, "doctor_id": owner.doctor_id}
        clinic = {"clinic_id": owner.clinic_id}
        slot = make_slot(owner=owner)
        user_id, unique = uuid.uuid4(), str(uuid.uuid4())
        patient = {"patient_name": "A", "patient_phone": "+919876543210", "language": "en"}
        times = {"start_ts": slot.start_ts, "end_ts": slot.end_ts}
        rule = {"weekday": 0, "start_time": "09:00", "end_time": "10:00", "slot_minutes": 30}
        user = {"id": user_id, "email": f"{unique}@example.com", "password_hash": "x"}
        token = {"user_id": user_id, "family_id": user_id, "token_hash": unique}
        for model, values in [
            (Booking, ids | patient | times | {"slot_id": slot.id}),
            (AvailabilityRule, ids | rule),
            (CallLog, clinic | {"call_id": "c"}),
            (User, clinic | user | {"role": "staff"}),
            (RefreshToken, clinic | token | {"expires_at": slot.end_ts}),
            (ApiKey, clinic | {"key_hash": unique, "name": "k"}),
        ]:
            db.execute(insert(model).values(**values))
    db.commit()
    return tenant, other_tenant


def test_every_tenant_table_has_row_level_security(db):
    enabled = db.scalars(text("SELECT relname FROM pg_class WHERE relrowsecurity")).all()
    assert {table.name for table in TENANT_TABLES} == set(enabled)


@pytest.mark.parametrize("table", TENANT_TABLES, ids=lambda table: table.name)
def test_a_clinic_sees_and_changes_only_its_own_rows(full_tenants, db, table):
    mine, theirs = full_tenants
    column = clinic_column(table)
    count = select(text("count(*)")).select_from(table)
    foreign = column == theirs.clinic_id
    before = db.execute(select(table).where(foreign)).all()
    assert before
    db.commit()

    with SessionLocal() as session:
        assert session.scalar(count) == 0  # no clinic set
        use_clinic(session, mine.clinic_id)
        assert set(session.scalars(select(column))) == {mine.clinic_id}
        assert session.execute(update(table).where(foreign).values({column: column})).rowcount == 0
        if table.name not in ("clinics", "bookings", "call_logs", "api_keys"):
            assert session.execute(table.delete().where(foreign)).rowcount == 0
        session.commit()
    assert db.execute(select(table).where(foreign)).all() == before


def test_rows_cannot_be_written_into_another_clinic(tenant, other_tenant):
    for statement in (
        insert(Doctor).values(clinic_id=other_tenant.clinic_id, name="Mallory"),
        update(Doctor).values(clinic_id=other_tenant.clinic_id),
    ):
        with SessionLocal() as session:
            use_clinic(session, tenant.clinic_id)
            with pytest.raises(ProgrammingError, match="row-level security"):
                session.execute(statement)


def test_the_role_cannot_create_clinics_or_delete_bookings():
    for statement in (insert(Clinic).values(name="New"), Booking.__table__.delete()):
        with SessionLocal() as session, pytest.raises(ProgrammingError, match="permission denied"):
            session.execute(statement)


def test_the_setting_lasts_for_a_session_but_not_on_the_connection(tenant):
    count = select(text("count(*)")).select_from(Doctor)
    one_connection = create_engine(engine.url, pool_size=1, max_overflow=0)
    with SessionLocal(bind=one_connection) as session:
        use_clinic(session, tenant.clinic_id)
        assert session.scalar(count) == 1
        pid = session.scalar(text("SELECT pg_backend_pid()"))
        session.commit()
        assert session.scalar(count) == 1  # set again in the second transaction
        session.rollback()
        assert session.scalar(count) == 1
    with one_connection.connect() as connection:
        assert connection.scalar(text("SELECT pg_backend_pid()")) == pid  # the same connection
        assert connection.scalar(count) == 0
    one_connection.dispose()


def test_lookup_functions_are_locked_down(db):
    rows = db.execute(
        text(
            "SELECT proname, prosecdef, proconfig,"
            " has_function_privilege('dental_app', p.oid, 'EXECUTE') AS app,"
            " EXISTS (SELECT 1 FROM aclexplode(proacl) WHERE grantee = 0) AS everyone,"
            " proacl IS NULL AS default_acl"
            " FROM pg_proc p WHERE pronamespace = 'public'::regnamespace AND proname LIKE 'auth_%'"
        )
    ).all()
    assert {row.proname for row in rows} == {
        "auth_find_user",
        "auth_find_refresh_token",
        "auth_find_api_key",
    }
    for row in rows:
        assert row.prosecdef and row.app and not row.everyone and not row.default_acl
        assert row.proconfig == ["search_path=pg_catalog, public"]


def test_the_api_refuses_a_role_that_skips_row_level_security(monkeypatch):
    app_db.check_app_role()
    monkeypatch.setattr(app_db, "engine", create_engine(owner_engine().url))
    with pytest.raises(UnsafeSettings):
        app_db.check_app_role()


def test_foreign_keys_still_stop_cross_clinic_references(tenant, other_tenant):
    with SessionLocal() as session:
        use_clinic(session, tenant.clinic_id)
        slot = insert(Slot).values(
            clinic_id=tenant.clinic_id,
            doctor_id=other_tenant.doctor_id,
            start_ts=text("now()"),
            end_ts=text("now() + interval '1 hour'"),
        )
        with pytest.raises(IntegrityError):
            session.execute(slot)
