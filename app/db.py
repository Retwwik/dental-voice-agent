"""Two ways into the database.

The API connects as APP_ROLE, which row-level security limits to one clinic at a time.
Migrations and local commands connect as the owner of the tables, which is not limited.
"""

import uuid
from collections.abc import Iterator
from functools import cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine, event, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import UnsafeSettings, settings

APP_ROLE = "dental_app"

engine = create_engine(
    settings.database_url,
    pool_size=settings.db_pool_size,
    max_overflow=0,
    pool_pre_ping=True,
    hide_parameters=True,  # keep patient details out of error logs
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def _set_clinic(clinic_id: uuid.UUID):
    # True: the setting ends with the transaction, so a pooled connection never carries it over.
    return select(func.set_config("app.clinic_id", str(clinic_id), True))


@event.listens_for(SessionLocal, "after_begin")
def _set_clinic_for_transaction(session: Session, _, connection) -> None:
    clinic_id = session.info.get("clinic_id")
    if clinic_id is not None:
        connection.execute(_set_clinic(clinic_id))


def use_clinic(session: Session, clinic_id: uuid.UUID) -> None:
    """Let this session see one clinic's rows, in this transaction and later ones.

    Until this is called, row-level security shows the session nothing.
    """
    session.info["clinic_id"] = clinic_id
    if session.in_transaction():
        session.execute(_set_clinic(clinic_id))


def get_session() -> Iterator[Session]:
    """Routes commit explicitly; anything uncommitted is rolled back on close."""
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def check_app_role() -> None:
    """Refuse a role that Postgres would exempt from row-level security."""
    with engine.connect() as connection:
        exempt = connection.scalar(
            text(
                "SELECT rolsuper OR rolbypassrls OR EXISTS ("
                "  SELECT 1 FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                "  AND relkind = 'r' AND pg_has_role(current_user, relowner, 'MEMBER'))"
                " FROM pg_roles WHERE rolname = current_user"
            )
        )
    if exempt:
        raise UnsafeSettings(
            f"refusing to start: DATABASE_URL must use the {APP_ROLE} role, not a superuser or"
            " the owner of the tables, because row-level security does not apply to those"
        )


@cache
def owner_engine() -> Engine:
    if settings.is_production and "migration_database_url" not in settings.model_fields_set:
        raise UnsafeSettings("MIGRATION_DATABASE_URL must be set for this command")
    return create_engine(settings.migration_database_url, hide_parameters=True)


def owner_session() -> Session:
    """For local commands and tests only, never for requests."""
    return Session(owner_engine(), expire_on_commit=False)
