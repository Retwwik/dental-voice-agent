"""Serve the real API for the end-to-end tests, on a database of its own."""

import os

ADMIN = os.environ.get("E2E_POSTGRES_URL", "postgresql+psycopg://dental:dental@127.0.0.1:5432/")
DATABASE = "dental_e2e"

# Set before anything imports app.config. create_owner, which the tests run, is given the same.
os.environ["APP_ENV"] = "development"
os.environ["MIGRATION_DATABASE_URL"] = ADMIN + DATABASE

import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402

app_url = make_url(ADMIN + DATABASE).set(username="dental_app", password="dental_app")
os.environ["DATABASE_URL"] = app_url.render_as_string(hide_password=False)

from app import provision  # noqa: E402

with create_engine(ADMIN + "postgres", isolation_level="AUTOCOMMIT").connect() as connection:
    exists = text("SELECT 1 FROM pg_database WHERE datname = :name")
    if not connection.scalar(exists, {"name": DATABASE}):
        connection.execute(text(f"CREATE DATABASE {DATABASE}"))
command.upgrade(Config("alembic.ini"), "head")
provision.main()
uvicorn.run("app.main:app", port=int(os.environ["E2E_API_PORT"]))
