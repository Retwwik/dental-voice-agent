"""Create a demo clinic with two doctors, for local development. Safe to rerun."""

from sqlalchemy import select

from app.db import owner_session
from app.models import Clinic, Doctor

CLINIC_NAME = "Demo Dental Clinic"


def main() -> None:
    with owner_session() as session:
        clinic = session.scalar(select(Clinic).where(Clinic.name == CLINIC_NAME))
        if clinic is None:
            clinic = Clinic(name=CLINIC_NAME)
            session.add(clinic)
            session.flush()
            session.add_all(
                Doctor(clinic_id=clinic.id, name=name) for name in ("Dr. Demo One", "Dr. Demo Two")
            )
            session.commit()
        print(f"clinic_id={clinic.id}")
        doctors = select(Doctor).where(Doctor.clinic_id == clinic.id).order_by(Doctor.name)
        for doctor in session.scalars(doctors):
            print(f"doctor_id={doctor.id}  {doctor.name}")


if __name__ == "__main__":
    main()
