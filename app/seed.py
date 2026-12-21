"""Create a demo clinic with an owner and two doctors, for local development. Safe to rerun."""

import secrets
import sys

from sqlalchemy import select

from app.config import settings
from app.create_owner import NewOwner, create_owner
from app.db import owner_session
from app.models import Doctor, User

EMAIL = "owner@demo.example"


def main() -> None:
    if settings.is_production:
        sys.exit("make seed is for development only; use make create-owner")
    with owner_session() as session:
        owner = session.scalar(select(User).where(User.email == EMAIL))
        if owner is None:
            password = secrets.token_urlsafe(12)
            details = NewOwner(clinic_name="Demo Dental Clinic", email=EMAIL, password=password)
            owner = create_owner(session, details)
            session.add_all(
                Doctor(clinic_id=owner.clinic_id, name=name)
                for name in ("Dr. Demo One", "Dr. Demo Two")
            )
            session.commit()
            print(f"email={EMAIL}\npassword={password}  (shown only now)")
        print(f"clinic_id={owner.clinic_id}")
        doctors = select(Doctor).where(Doctor.clinic_id == owner.clinic_id).order_by(Doctor.name)
        for doctor in session.scalars(doctors):
            print(f"doctor_id={doctor.id}  {doctor.name}")


if __name__ == "__main__":
    main()
