import os

from dotenv import dotenv_values
from sqlalchemy import create_engine, make_url, text

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://dental:dental@127.0.0.1:5432/dental_test"
)
# Roles are shared by the whole server, so keep the password the development database uses.
DEV_URL = os.environ.get("DATABASE_URL") or dotenv_values(".env").get("DATABASE_URL")
APP_PASSWORD = (DEV_URL and make_url(DEV_URL).password) or "dental_app"
APP_URL = make_url(TEST_DATABASE_URL).set(username="dental_app", password=APP_PASSWORD)
# Must be set before anything imports app.config.
os.environ["APP_ENV"] = "development"
os.environ["CORS_ORIGINS"] = "https://app.example.com"
os.environ["DATABASE_URL"] = APP_URL.render_as_string(hide_password=False)
os.environ["MIGRATION_DATABASE_URL"] = TEST_DATABASE_URL
os.environ["DB_POOL_SIZE"] = "60"

from datetime import UTC, datetime, timedelta  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from helpers import OWNER_TOKENS, owner_of  # noqa: E402

from app import provision  # noqa: E402
from app.db import owner_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Clinic, Doctor, Slot, User  # noqa: E402
from app.tokens import issue_access_token  # noqa: E402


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
        # Two test runs on one server would otherwise change the shared role at the same time.
        conn.execute(text("SELECT pg_advisory_lock(20261221)"))
        command.upgrade(Config("alembic.ini"), "head")
        provision.main()
    admin.dispose()


@pytest.fixture(scope="session")
def anonymous(database):
    """Sends only the credentials a test gives it."""
    with TestClient(app) as test_client:
        yield test_client


class OwnerClient(TestClient):
    def request(self, method, url, **kwargs):
        kwargs["headers"] = owner_of(url) | (kwargs.get("headers") or {})
        return super().request(method, url, **kwargs)


@pytest.fixture(scope="session")
def client(database):
    """Acts as the owner of whichever clinic is in the URL."""
    with OwnerClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean_tables(database):
    with owner_session() as session:
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        session.execute(text(f"TRUNCATE {tables}"))
        session.commit()


@pytest.fixture
def db():
    """Connects as the tables' owner, so it sees every clinic."""
    with owner_session() as session:
        yield session


def make_tenant(db, name, timezone="Asia/Kolkata"):
    clinic = Clinic(name=name, timezone=timezone)
    db.add(clinic)
    db.flush()
    doctor = Doctor(clinic_id=clinic.id, name=f"Dr. {name}")
    owner = User(
        clinic_id=clinic.id, email=f"owner@{clinic.id}.example", password_hash="x", role="owner"
    )
    db.add_all([doctor, owner])
    db.commit()
    token = issue_access_token(owner, datetime.now(UTC))
    OWNER_TOKENS[str(clinic.id)] = token
    return SimpleNamespace(
        clinic_id=clinic.id,
        doctor_id=doctor.id,
        owner_id=owner.id,
        token=token,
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
