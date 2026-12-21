"""Extend every clinic's slots to the end of its rolling window. Run daily; safe to rerun.

The owner of the tables is used only to list the clinics. The work itself is done one clinic at a
time as the API's role, so row-level security applies to it.
"""

import sys
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, owner_session, use_clinic
from app.errors import NotFound
from app.models import Clinic, Doctor
from app.rules import SlotChanges, top_up_slots


def top_up_clinic(session: Session, clinic_id: uuid.UUID) -> tuple[SlotChanges, int]:
    """Commits after each doctor, to keep locks short. Also returns how many doctors failed."""
    use_clinic(session, clinic_id)
    clinic = session.get(Clinic, clinic_id)
    doctors = select(Doctor.id).where(Doctor.clinic_id == clinic_id).order_by(Doctor.id)
    doctor_ids = session.scalars(doctors).all()
    session.commit()
    created = removed = failed = 0
    for doctor_id in doctor_ids:
        try:
            changes = top_up_slots(session, clinic, doctor_id)
            session.commit()
        except NotFound:  # deleted since the list was read
            session.rollback()
        except Exception as error:
            session.rollback()
            failed += 1
            # Not the message, which can contain a whole row.
            print(f"doctor_id={doctor_id} failed: {type(error).__name__}", file=sys.stderr)
        else:
            created += changes.created
            removed += changes.removed
    return SlotChanges(created, removed), failed


def main() -> None:
    with owner_session() as session:
        clinic_ids = session.scalars(select(Clinic.id).order_by(Clinic.id)).all()
    created = removed = failed = 0
    for clinic_id in clinic_ids:
        with SessionLocal() as session:
            changes, failures = top_up_clinic(session, clinic_id)
        created += changes.created
        removed += changes.removed
        failed += failures
    print(f"clinics={len(clinic_ids)} created={created} removed={removed} failed={failed}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
