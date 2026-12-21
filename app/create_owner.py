"""Create a clinic and its owner. The only way to add a clinic.

Reads CLINIC_NAME, OWNER_EMAIL and OWNER_PASSWORD, and asks for any that are missing. The password
is never a command-line argument, because other users can see those.
"""

import os
import sys
from getpass import getpass

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.db import owner_session
from app.errors import Conflict, constraint_as_conflict
from app.fields import Email, NewPassword, ShortText
from app.models import Clinic, User
from app.security import hash_password


class NewOwner(BaseModel):
    clinic_name: ShortText
    email: Email
    password: NewPassword


def create_owner(session: Session, details: NewOwner) -> User:
    clinic = Clinic(name=details.clinic_name)
    session.add(clinic)
    session.flush()
    user = User(
        clinic_id=clinic.id,
        email=details.email,
        password_hash=hash_password(details.password),
        role="owner",
    )
    session.add(user)
    with constraint_as_conflict("uq_users_email", "that email is already in use"):
        session.flush()
    return user


def main() -> None:
    try:
        details = NewOwner(
            clinic_name=os.environ.get("CLINIC_NAME") or input("Clinic name: "),
            email=os.environ.get("OWNER_EMAIL") or input("Owner email: "),
            password=os.environ.get("OWNER_PASSWORD") or getpass("Password (12+ characters): "),
        )
        with owner_session() as session:
            user = create_owner(session, details)
            session.commit()
    except ValidationError as error:
        # Not str(error), which repeats the input.
        sys.exit("\n".join(f"{item['loc'][0]}: {item['msg']}" for item in error.errors()))
    except Conflict as error:
        sys.exit(str(error))
    print(f"clinic_id={user.clinic_id}\nuser_id={user.id}")


if __name__ == "__main__":
    main()
