import os

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://dental:dental@127.0.0.1:5432/dental_test"
)
# Must be set before anything imports app.config.
os.environ["APP_ENV"] = "development"
os.environ["CORS_ORIGINS"] = "https://app.example.com"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["DB_POOL_SIZE"] = "60"

from datetime import UTC, datetime, timedelta  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Clinic, Doctor, Slot  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    """Create the test database if needed and bring it up to date with the real migrations."""
    url = make_url(TEST_DATABASE_URL)
    assert url.database and url.database.endswith("_test"), "refusing to use a non-test database"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        found = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        )
        if not found:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(scope="session")
def client(database):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean_tables(database):
    with SessionLocal() as session:
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        session.execute(text(f"TRUNCATE {tables}"))
        session.commit()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def make_tenant(db, name, timezone="Asia/Kolkata"):
    clinic = Clinic(name=name, timezone=timezone)
    db.add(clinic)
    db.flush()
    doctor = Doctor(clinic_id=clinic.id, name=f"Dr. {name}")
    db.add(doctor)
    db.commit()
    return SimpleNamespace(
        clinic_id=clinic.id,
        doctor_id=doctor.id,
        url=f"/clinics/{clinic.id}",
        doctor_url=f"/clinics/{clinic.id}/doctors/{doctor.id}",
    )


@pytest.fixture
def tenant(db):
    return make_tenant(db, "Alpha")


@pytest.fixture
def other_tenant(db):
    return make_tenant(db, "Beta")


@pytest.fixture
def make_slot(db, tenant):
    """Insert a 30-minute slot directly. Consecutive calls do not overlap."""
    count = 0

    def make(start=None, minutes=30, owner=tenant, **fields):
        nonlocal count
        if start is None:
            start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1, hours=count)
            count += 1
        slot = Slot(
            clinic_id=owner.clinic_id,
            doctor_id=owner.doctor_id,
            start_ts=start,
            end_ts=start + timedelta(minutes=minutes),
            **fields,
        )
        db.add(slot)
        db.commit()
        return slot

    return make
