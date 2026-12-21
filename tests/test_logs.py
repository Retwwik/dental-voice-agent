import json
import logging

import pytest
from sqlalchemy.exc import IntegrityError
from test_bookings import confirm

from app import bookings
from app.logs import JsonFormatter, mask
from app.models import Booking

NAME, PHONE = "Zebedee Quartz", "+919876543210"


@pytest.fixture
def lines():
    """Every log line written during the test, as text."""
    written = []

    class Capture(logging.Handler):
        def emit(self, record):
            written.append(self.format(record))

    handler = Capture()
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)
    yield written
    logging.getLogger().removeHandler(handler)


def test_requests_are_logged_with_their_id_and_no_patient_details(client, tenant, make_slot, lines):
    response = confirm(client, tenant, make_slot(), patient_name=NAME, patient_phone=PHONE)
    assert response.status_code == 201
    entry = next(e for e in map(json.loads, lines) if e["message"] == "request")
    assert entry["request_id"] == response.headers["x-request-id"]
    assert (entry["method"], entry["status"]) == ("POST", 201)
    assert entry["route"] == "/clinics/{clinic_id}/bookings"
    assert NAME not in "".join(lines) and "9876543210" not in "".join(lines)


def test_a_crash_is_a_plain_500_and_does_not_log_the_failing_row(
    client, db, tenant, make_slot, lines, monkeypatch
):
    slot = make_slot()

    def break_constraint(session, clinic_id, details):
        session.add(
            Booking(
                clinic_id=clinic_id,
                doctor_id=tenant.doctor_id,
                slot_id=slot.id,
                start_ts=slot.start_ts,
                end_ts=slot.end_ts,
                patient_name=NAME,
                patient_phone="98765",
                language="en",
            )
        )
        try:
            session.flush()
        except IntegrityError as error:
            # Postgres hides the row from roles under row-level security, but not from others.
            error.add_detail(f"Failing row contains ({NAME})")
            assert NAME in str(error)
            raise

    monkeypatch.setattr(bookings, "confirm_booking", break_constraint)
    response = confirm(client, tenant, slot)
    assert response.status_code == 500
    assert response.json() == {"detail": "internal server error"}
    assert NAME not in "".join(lines)
    entry = next(e for e in map(json.loads, lines) if "exception" in e)
    assert entry["exception"]["type"] == "IntegrityError"
    assert entry["exception"]["constraint"] == "ck_bookings_phone_e164"


def test_validation_errors_do_not_repeat_the_input(client, tenant, make_slot):
    response = confirm(client, tenant, make_slot(), patient_phone="secret-value")
    assert response.status_code == 422
    assert "secret-value" not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "patient_phone"]


def test_phones_and_secrets_are_masked():
    assert mask(f"call {PHONE} or 9876543210") == "call ***********10 or ********10"
    for secret in ("eyJhbGci.eyJzdWIi.c2ln", "dva_abc-123", "dvr_abc_123", "Bearer abc"):
        assert secret.split()[-1] not in mask(f"got {secret} here")
    clinic = "clinic 7d9f0c1e-1111-4222-8333-123456789012"
    assert mask(clinic) == clinic
