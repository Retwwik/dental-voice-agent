# Dental clinic booking backend

[![CI](https://github.com/Retwwik/dental-voice-agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Retwwik/dental-voice-agent/actions/workflows/ci.yml)

Multi-tenant booking API for dental clinics: slots, weekly availability, holds and bookings.
Phase 1 has no auth, voice or frontend. Design decisions are in [CLAUDE.md](CLAUDE.md).

> **Do not deploy this publicly.** There is no authentication yet. See [Known limitations](#known-limitations).

## Quick start

You need Python 3.12, Docker and GNU Make. On Windows, install Make with
`winget install ezwinports.make`, then open a new terminal.

```sh
make up     # create .venv, start Postgres, apply migrations
make seed   # create a demo clinic with two doctors and print their IDs
make run    # serve http://127.0.0.1:8000 (interactive docs at /docs)
make test   # run all tests on a separate dental_test database
```

`make lint` runs Ruff. `make down` stops Postgres and keeps its data.
To change the defaults, copy `.env.example` to `.env`.

## API

Every path starts with `/clinics/{clinic_id}`.

| Method and path | Purpose |
|---|---|
| `GET /slots?doctor_id=&from_date=&to_date=` | List available future slots |
| `POST /doctors/{doctor_id}/slots` | Create a slot at any time, such as 12:20 |
| `PATCH /slots/{slot_id}` | Move, resize, block or reopen a slot |
| `DELETE /slots/{slot_id}` | Delete a slot that has no booking history |
| `GET, POST /doctors/{doctor_id}/rules` | List or add weekly availability rules |
| `PATCH, DELETE /doctors/{doctor_id}/rules/{rule_id}` | Change or remove a rule |
| `POST /doctors/{doctor_id}/slots/generate` | Create slots from the rules, up to 92 days at a time |
| `POST /doctors/{doctor_id}/block-day` | Block a day and return its existing bookings |
| `POST /slots/{slot_id}/hold` | Hold a slot for a call for 2 minutes |
| `POST /bookings` | Confirm a booking, with or without a hold |
| `POST /bookings/{booking_id}/cancel` | Cancel a booking |
| `GET /doctors/{doctor_id}/bookings?from_date=&to_date=&status=` | List a doctor's bookings |

`GET /health` checks the API and the database.

### Conventions

- Timestamps you send need an offset, such as `2030-01-15T12:20:00+05:30`. Responses use the
  clinic's timezone. Dates and rule times are clinic-local.
- Weekdays run from 0 (Monday) to 6 (Sunday).
- Phone numbers are E.164, such as `+919876543210`.
- Errors: `404` not found in this clinic, `409` conflict, `422` invalid input.

### Booking during a call

1. `POST /slots/{slot_id}/hold` with `{"call_id": "..."}` returns a `hold_token`.
   A call has one hold at a time: holding another slot moves it, and if that slot is taken the
   first hold is kept.
2. `POST /bookings` with `slot_id`, `hold_token`, `patient_name`, `patient_phone` and an optional
   `language` returns `201`. Retrying with the same token returns the original booking with `200`.
   If the retry has a different `patient_name` or `patient_phone`, it returns `409` instead.

An expired hold can still be confirmed if nobody else has taken the slot.

## Concurrency

Booking is a single conditional `UPDATE`; if it changes no rows, the API returns `409`.
Constraints in Postgres also prevent overlapping slots and a second confirmed booking.

The concurrency tests send 50 simultaneous HTTP requests to a live server, each with its own
thread and database connection. They wait until Postgres reports all 50 blocked at once before
releasing them. One test races the bare SQL `UPDATE` in the same way.

## Known limitations

- **No auth yet: do not deploy publicly.** Anyone who can reach the API can read patient names and
  phone numbers, and change any clinic's data, if they know its ID.
- **Tenant isolation relies on the application.** Queries filter by clinic and foreign keys prevent
  cross-clinic references, but Postgres row-level security is not enabled yet.
- **No rate limiting.** A caller using many call IDs could hold many slots.
- **No endpoints for clinics or doctors.** Use `make seed` or SQL.
- **Slots are not generated automatically.** Call the generate endpoint. Changing a rule does not
  change slots that already exist.
- **No single step to unblock a day.** Delete or reopen its blocked slots one by one, then generate
  again. The block-day response lists their IDs.
- **Moving a slot also changes the time shown on its cancelled bookings**, because bookings store
  only the slot ID.
- **Phone checks cover the format only**, not whether the number exists.
- **`call_logs` is only a table.** Nothing writes to it yet.
- **The Compose file is for local development.** Its password is in the repository.
