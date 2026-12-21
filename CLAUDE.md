# Dental clinic booking

Multi-tenant booking API for dental clinics. Phase 1 was the booking core, Phase 2a added
authentication and the rest of the API, Phase 2b added the doctor app in `web/`. **No voice yet.**

Stack: Python 3.12, FastAPI, PostgreSQL 16 (docker-compose), SQLAlchemy 2 (sync, psycopg 3), Alembic,
PyJWT, argon2-cffi, pytest. App: React, TypeScript, Vite, TanStack Query, React Router, Tailwind, Radix.

## Decisions

### Tenancy
- Every table has `clinic_id` (`clinics` is the tenant itself, keyed by `id`). The one exception is
  `login_attempts`, because a failed login may not belong to any clinic.
- Every query filters by `clinic_id`. Composite foreign keys stop a row referencing another clinic's data.
- The clinic comes from the credential. If the URL names another clinic, the answer is 404, never 403,
  and is the same as for a clinic that does not exist.
- Row-level security is the second layer. The API connects as `dental_app`, which is not a superuser and
  does not own the tables; it refuses to start otherwise. `use_clinic` sets `app.clinic_id` with a
  transaction-scoped `set_config` at the start of every transaction. If it is unset, no rows are visible.
- Login, refresh and API keys must look something up before the clinic is known. They use three
  `SECURITY DEFINER` functions (`auth_find_*`) with `search_path = pg_catalog, public`, qualified table
  names, and `EXECUTE` for `dental_app` only. Do not add more without a strong reason.
- A new tenant table needs a grant and a `one_clinic` policy in its migration. The tests check this.

### Credentials and roles
- Order of checks: 401 missing or invalid credential, 404 wrong clinic, 403 role not allowed.
- `ClinicDep` allows owner and staff. `AgentClinicDep` also allows API keys. `OwnerClinicDep` is owner only.
  Every route under `/clinics/{clinic_id}` uses one of them.
- Agent keys may only list open slots, hold, confirm, cancel, and read the clinic (which includes doctors'
  ids and names). Staff may do everything except manage users and API keys, change the clinic settings, and
  add, rename or delete doctors. They do manage doctors' weekly rules, slots and blocked days.
- Every endpoint is listed with its roles in `tests/test_access.py`. A new one fails the tests until it is.
- Access tokens: HS256 JWT, 15 minutes, claims `sub, clinic_id, role`. `read_access_token` is the only code
  that knows the format, so that Cognito can replace it. Each request also loads the user, who must exist
  and be active, and whose `tokens_revoked_at` must be earlier than the token. The role comes from the
  user row, not the claim.
- Refresh tokens: 7 days, renewed on each rotation, single use, stored as SHA-256. Reusing one revokes its
  whole family. This is deliberately strict: the client sends one refresh at a time.
- Browsers get the refresh token only as an `HttpOnly; Secure; SameSite=Strict` cookie for `/auth`. Any
  request that sets or uses the cookie must have an `Origin` from `CORS_ORIGINS`. Others use the JSON body.
- Failed logins per 15 minutes: 5 per (email, IP), 30 per email, 30 per IP. Attempts are counted before the
  password is checked and forgiven on success. An IPv6 address counts as its /64.
- API keys: stored as SHA-256 and shown once. `last_used_at` is updated at most once a minute, outside the
  booking transaction and without waiting, so that one clinic's calls never queue on it.
- One email belongs to one clinic. Owners come from `make create-owner`; the API only creates staff.

### Slots
- Columns: `id, clinic_id, doctor_id, start_ts, end_ts, status, hold_expires_at`, where status is
  `available | held | booked | blocked`.
- Supporting columns: `hold_token`, `held_by_call_id`, `block_on_cancel`, `day_block`, `from_rule`.
- A doctor's slots can never overlap (Postgres exclusion constraint).
- `GET /doctors/{id}/slots` is the doctor app's calendar: every status, without patient data. Days closed
  by block-day come back as `blocked_dates`, and their `filler` slots are left out.
- `get_available_slots` returns only future slots. Dates are read, and times shown, in the clinic's
  timezone (default `Asia/Kolkata`). Timestamps are stored as `timestamptz`; API input must carry an offset.

### Automatic slots
- Changing a rule regenerates the doctor's slots in the same transaction, from today to the end of the
  window (`clinics.slot_window_weeks`, default 8).
- Only future open slots with `from_rule` that match no rule are removed. Open includes expired holds.
  Moving a slot clears `from_rule`. Slots from before the column existed are treated as custom.
- `doctors.slots_generated_to` is how far the window has been filled. The top-up starts after it, so
  slots deleted or moved by hand do not come back every day.
- `app/top_up.py` runs daily in production. It lists clinics as the tables' owner, then works in each as
  `dental_app` with `use_clinic`, committing per doctor. It must stay safe to rerun.
- Unblocking a day also applies the rules to it, since they could not while it was blocked.
- Removing a slot sets `slot_id` to NULL on its cancelled bookings.

### Bookings
- Store ONLY `booking_id, clinic_id, doctor_id, slot_id, start_ts, end_ts, patient_name, patient_phone, status, language, created_at`.
- `start_ts` and `end_ts` are copied from the slot by the `UPDATE` that books it, and never change. Lists
  and responses use them, not the slot's. `slot_id` is NULL only if the booking was cancelled and its slot
  has since been removed.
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
- `day_block` records what blocking a day did: `filler` slots fill gaps, `closed` slots were open.
  Unblocking deletes fillers and reopens closed slots. Slots blocked or edited by hand are left alone.
  Booked slots only lose `block_on_cancel`.
- Otherwise, cancelling reopens the slot. The booking row is kept as `cancelled`.

### Clinics and doctors
- The timezone cannot change while the clinic has current or future slots.
- Deleting a doctor deletes their rules and slots, but is refused if they have any booking history.
- `max_concurrent_calls` is only stored. The voice phase will enforce it.

### Doctor app (`web/`)
- The access token is only in memory (`src/auth/session.ts`). `localStorage` holds the time of last activity
  and a pending logout, never a token or patient data.
- One refresh at a time: a shared promise within a tab and a Web Lock between tabs, with `keepalive`. Logging
  in and out takes the same lock. Only a 401 or 403 from `/auth/refresh` ends the session; a network error
  or 5xx does not.
- 30 minutes without activity logs out every tab (`src/config.ts`), including time while closed.
- The app and API share an origin through a proxy for `/auth` and `/clinics`. No prefix: the cookie is only
  sent to `/auth`. App routes must not start with either.
- The service worker caches the app's own files only. Never add runtime caching of API responses.
- No analytics, no `console`, and no patient data in URLs. Mutations are dropped from the cache at once.
- `onUserChange` clears the query cache before the screen reacts to a login or logout, never after.
- Hiding what a role cannot do is for convenience. The API decides, and a 403 must still be handled.
- Dates are `YYYY-MM-DD` strings in the clinic's timezone (`src/lib/dates.ts`), never the device's.
- Text goes in `src/locales/en.json`. `src/api/schema.d.ts` is generated: run `make web-types`.

### Configuration and logs
- `APP_ENV` defaults to `production`, which ignores `.env` and refuses default secrets. Make sets
  `development`.
- `DATABASE_URL` is the restricted role. `MIGRATION_DATABASE_URL` is the owner of the tables, used by
  migrations, `make seed`, `make create-owner` and `make top-up-slots` (only to list clinics), and by
  `owner_session` in tests. Never use it in a request.
- Logs are JSON with a request ID. Never log bodies, query strings, raw paths, tokens, names or phone
  numbers. Exceptions are logged without their message, which can contain a whole row.

## Conventions
- One module per feature in `app/` (schemas, logic, router). Logic functions take a `Session` and
  `clinic_id`, so the voice agent can call them later. The session needs `use_clinic` first.
- Code that changes a doctor's schedule locks the doctor row first (`lock_doctor`).
- Code that locks several slots locks them in `id` order, to avoid deadlocks.
- Schema changes go through Alembic. Tests run the migrations on a real Postgres `*_test` database.
- Concurrency tests must prove real overlap, with connection pool size >= parallelism.
- Small commits. Run `make test` before each one, and `make web-check` if it touches `web/` or an endpoint.
  Run `make e2e` before pushing.
