# Dental clinic booking backend

Multi-tenant booking API for dental clinics. Phase 1 is the booking core only:
**no auth, no voice, no frontend yet.**

Stack: Python 3.12, FastAPI, PostgreSQL 16 (docker-compose), SQLAlchemy 2 (sync, psycopg 3), Alembic, pytest.

## Decisions

### Tenancy
- Every table has `clinic_id` (`clinics` is the tenant itself, keyed by `id`).
- Every query filters by `clinic_id`. Composite foreign keys stop a row referencing another clinic's data.
- Another clinic's row is reported as 404, never 403. Postgres RLS comes later.

### Slots
- Columns: `id, clinic_id, doctor_id, start_ts, end_ts, status, hold_expires_at`, where status is
  `available | held | booked | blocked`.
- Supporting columns: `hold_token`, `held_by_call_id`, `block_on_cancel`.
- A doctor's slots can never overlap (Postgres exclusion constraint).
- `get_available_slots` returns only future slots. Dates are read, and times shown, in the clinic's
  timezone (default `Asia/Kolkata`). Timestamps are stored as `timestamptz`; API input must carry an offset.

### Bookings
- Store ONLY `booking_id, clinic_id, doctor_id, slot_id, patient_name, patient_phone, status, language, created_at`.
- **No health data**, anywhere: no reason for visit, notes or transcripts, including in `call_logs`.
- `patient_phone` is E.164 (`+919876543210`), checked by the API and the database.

### Atomic booking
- `UPDATE slots SET status='booked' WHERE id=? AND status='available'`; zero rows = conflict (409).
  Never read the status and then write it.
- The same single `UPDATE` also accepts an expired hold, or a live hold with the matching `hold_token`.
- A partial unique index allows one confirmed booking per slot, as a backstop.

### Holds
- Holds last 2 minutes, measured by the database clock. Expiry is evaluated in queries; there is no background job.
- One active hold per `call_id` per clinic. Holding another slot moves the hold. If the new slot is
  taken, the old hold is kept.
- Confirm is idempotent per `hold_token`: a retry returns the original booking, or 409 if
  `patient_name` or `patient_phone` differs. The token stays on the booked slot (not on the booking)
  and is cleared on cancel.

### Blocking and cancelling
- Blocking a day keeps existing bookings and returns them. It sets `block_on_cancel` on their slots,
  so cancelling one later does not reopen the day.
- Otherwise, cancelling reopens the slot. The booking row is kept as `cancelled`.

## Conventions
- One module per feature in `app/` (schemas, logic, router). Logic functions take a `Session` and
  `clinic_id`, so the voice agent can call them later.
- Code that changes a doctor's schedule locks the doctor row first (`lock_doctor`).
- Code that locks several slots locks them in `id` order, to avoid deadlocks.
- Schema changes go through Alembic. Tests run the migrations on a real Postgres `*_test` database.
- Concurrency tests must prove real overlap, with connection pool size >= parallelism.
- Small commits. Run `make test` before each one.
