# Dental clinic booking

[![CI](https://github.com/Retwwik/dental-voice-agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Retwwik/dental-voice-agent/actions/workflows/ci.yml)

Multi-tenant booking API for dental clinics: slots, weekly availability, holds and bookings, with
logins for clinic staff and API keys for voice agents. It includes a web app for doctors and staff.
There is no voice agent yet.
Design decisions are in [CLAUDE.md](CLAUDE.md).

## Quick start

You need Python 3.12, Docker and GNU Make. On Windows, install Make with
`winget install ezwinports.make`, then open a new terminal.

```sh
make up     # create .venv, start Postgres, apply migrations
make seed   # create a demo clinic with two doctors, and print its login and IDs
make run    # serve http://127.0.0.1:8000 (interactive docs at /docs)
make test   # run all tests on a separate dental_test database
```

`make lint` runs Ruff. `make down` stops Postgres and keeps its data.
`make create-owner` creates a clinic and its owner. `make top-up-slots` extends every clinic's slots to
the end of its [rolling window](#automatic-slots). To change the defaults, copy `.env.example` to
`.env`.

If you have a `.env` from Phase 1, copy the two database URLs from `.env.example`: the API now uses
its own restricted database role. A demo clinic from Phase 1 has no login, so run `make seed` again.

## The doctor app

A web app for doctors and staff, in [web/](web), that can be installed on a phone. You also need
Node 22.12 or later.

```sh
make run    # the API, in one terminal
make web    # the app at http://localhost:3000, in another
```

Log in with the email and password that `make seed` printed. Use Chrome, Edge or Firefox for this:
Safari may refuse the login cookie without HTTPS.

| Command | Purpose |
|---|---|
| `make web-check` | Lint, type-check, unit tests and build |
| `make e2e` | End-to-end tests in Chromium, against the real API and a separate `dental_e2e` database |
| `make web-types` | Update the app's API types after changing an endpoint. CI fails if they are out of date |

The app logs out after 30 minutes without activity, in every tab, with a warning one minute before.
Time while the app is closed counts too. To change this, edit `IDLE_LIMIT_MS` and `IDLE_WARNING_MS` in
[web/src/config.ts](web/src/config.ts). All text is in
[web/src/locales/en.json](web/src/locales/en.json), ready to translate.

### On your phone, over Wi-Fi

A phone needs HTTPS with a certificate it trusts, both to log in and to install the app.
[mkcert](https://github.com/FiloSottile/mkcert) makes one for your computer.

1. Install mkcert (`winget install FiloSottile.mkcert`, or `brew install mkcert`) and open a new
   terminal. Run `mkcert -install` once.
2. Find your computer's address on the Wi-Fi with `ipconfig` (Windows) or `ifconfig`. The steps below
   use `192.168.1.20`. Then run `make web-cert HOST=192.168.1.20`.
3. Allow the phone's origin in the API. Copy `.env.example` to `.env` if you have none, and set:

   ```sh
   CORS_ORIGINS=http://localhost:3000,https://192.168.1.20:3000
   ```

   It is the address the phone opens, with `https`, the port, and no slash at the end.
4. Trust the certificate on the phone. `mkcert -CAROOT` prints a folder; send **only** `rootCA.pem` from
   it to the phone. Never share `rootCA-key.pem`: whoever has it can imitate any website to that phone.
   - **Android:** Settings, search for "CA certificate", and install the file.
   - **iPhone:** open the file, install it under Settings > General > VPN & Device Management, then turn it
     on under Settings > General > About > Certificate Trust Settings.
5. Restart `make run`, and run `make web-https` instead of `make web`. If Windows asks, allow Node.js on
   private networks.
6. Open `https://192.168.1.20:3000` on the phone and log in. To install it, choose "Install app" or "Add
   to Home screen" in Chrome's menu, or Share > Add to Home Screen in Safari.

`make web-https` serves a production build, so run it again to see changes. Anyone on the same network can
open the app, so use a network you trust, and demo data only. If the computer's address changes, repeat
steps 2, 3 and 5. Remove the certificate from the phone when you no longer need it.

| Problem | Likely cause |
|---|---|
| "This address is not allowed to log in" | Step 3: the origin does not match exactly, or the API was not restarted |
| The browser warns about the certificate, or offers no install | Step 4: the certificate is not trusted yet |
| The page does not open at all | The firewall, or the phone is on another network |

## Logging in

| Method and path | Purpose |
|---|---|
| `POST /auth/login` | Exchange an email and password for an access token and a refresh token |
| `POST /auth/refresh` | Exchange a refresh token for new tokens |
| `POST /auth/logout` | End this login |
| `POST /auth/logout-all` | End all of the user's logins at once, including access tokens |

Send the access token as `Authorization: Bearer <token>`. It lasts 15 minutes. The refresh token lasts
7 days and works once: each refresh returns a new one. **Send one refresh at a time.** Reusing an old
token looks like theft and ends that login.

- **Browser apps** log in with `"refresh_token_in": "cookie"`. The refresh token is then only in a
  cookie that scripts cannot read, and `/auth/refresh` and `/auth/logout` need no body. Send these
  requests with credentials included, from an origin listed in `CORS_ORIGINS`. The app and the API must
  share a site, such as `app.example.com` and `api.example.com`.
- **Other clients** get the refresh token in the response and send it as `{"refresh_token": "..."}`.

`/auth/logout` stops further refreshes, but that login's access token works until it expires. Use
`/auth/logout-all` to end access at once.

After 5 failed logins in 15 minutes for one email from one address, or 30 for an email or an address in
total, the API returns `429` with `Retry-After`.

Voice agents send an API key as `X-API-Key: <key>` instead.

## API

Every path starts with `/clinics/{clinic_id}`.

Staff can use everything except the endpoints marked "Owner".
Endpoints marked "agent" also accept an API key.

| Method and path | Purpose | Agent |
|---|---|---|
| `GET /` (the clinic path itself) | Clinic settings, and the doctors' names | agent |
| `PATCH /` (the clinic path itself) | Owner: change name, agent name, languages, timezone, `max_concurrent_calls` or `slot_window_weeks` | |
| `GET /doctors` | List doctors | |
| `POST /doctors` | Owner: add a doctor | |
| `GET /doctors/{doctor_id}` | Read a doctor | |
| `PATCH, DELETE /doctors/{doctor_id}` | Owner: rename or delete a doctor | |
| `GET /slots?doctor_id=&from_date=&to_date=` | List available future slots | agent |
| `GET /doctors/{doctor_id}/slots?from_date=&to_date=` | A doctor's whole calendar for up to 31 days: slots of every status, and the days closed by block-day | |
| `POST /doctors/{doctor_id}/slots` | Create a slot at any time, such as 12:20 | |
| `PATCH /slots/{slot_id}` | Move, resize, block or reopen a slot | |
| `DELETE /slots/{slot_id}` | Delete a slot that has no booking history | |
| `GET, POST /doctors/{doctor_id}/rules` | List or add weekly availability rules. Adding one generates slots | |
| `PATCH, DELETE /doctors/{doctor_id}/rules/{rule_id}` | Change or remove a rule, and regenerate slots | |
| `POST /doctors/{doctor_id}/slots/generate` | Create slots from the rules for any range of up to 92 days, such as past the rolling window | |
| `POST /doctors/{doctor_id}/block-day` | Block a day and return its existing bookings | |
| `POST /doctors/{doctor_id}/unblock-day` | Undo that. Slots blocked one by one stay blocked | |
| `POST /slots/{slot_id}/hold` | Hold a slot for a call for 2 minutes | agent |
| `POST /bookings` | Confirm a booking, with or without a hold | agent |
| `POST /bookings/{booking_id}/cancel` | Cancel a booking | agent |
| `GET /bookings?from_date=&to_date=&status=&doctor_id=` | List the clinic's bookings for up to 31 days | |
| `GET /doctors/{doctor_id}/bookings?from_date=&to_date=&status=` | List a doctor's bookings | |
| `GET, POST /users` | Owner: list users or add a staff login | |
| `PATCH, DELETE /users/{user_id}` | Owner: deactivate, reactivate or delete a staff login | |
| `GET, POST /api-keys` | Owner: list keys or create one. The key is shown only once | |
| `POST /api-keys/{key_id}/revoke` | Owner: revoke a key | |

`GET /health` checks the API and the database.

### Conventions

- Timestamps you send need an offset, such as `2030-01-15T12:20:00+05:30`. Responses use the
  clinic's timezone. Dates and rule times are clinic-local.
- Weekdays run from 0 (Monday) to 6 (Sunday).
- Phone numbers are E.164, such as `+919876543210`.
- Errors: `401` missing or invalid credentials, `403` not allowed for this role, `404` not found in
  this clinic (or not your clinic), `409` conflict, `422` invalid input, `429` too many failed logins.
- Every response has an `X-Request-ID`, which is also in the logs.

### Automatic slots

Slots follow the weekly rules for a rolling window, from today up to `slot_window_weeks` ahead (8 by
default, 1 to 26).

- **Adding, changing or removing a rule** regenerates that doctor's slots at once. Future open slots that
  came from a rule and no longer match any are removed. Held, booked and blocked slots are never touched,
  nor are custom slots, including slots that were moved by hand.
- **A daily job** (`make top-up-slots`) adds the days that have entered the window since it last ran. It
  is safe to rerun. It also removes slots that were held or booked when their rule changed, and have
  reopened since. A new `slot_window_weeks` takes effect here or at the next rule change; shortening the
  window removes nothing.
- **To close a time for good, block its slot.** The daily job does not bring back a slot you deleted or
  moved, but changing a rule or unblocking the day does.

### Booking during a call

1. `POST /slots/{slot_id}/hold` with `{"call_id": "..."}` returns a `hold_token`.
   A call has one hold at a time: holding another slot moves it, and if that slot is taken the
   first hold is kept.
2. `POST /bookings` with `slot_id`, `hold_token`, `patient_name`, `patient_phone` and an optional
   `language` returns `201`. Retrying with the same token returns the original booking with `200`.
   If the retry has a different `patient_name` or `patient_phone`, it returns `409` instead.

A booking keeps the times it was made for, even if its slot is later moved or removed. `slot_id` is
`null` on a cancelled booking whose slot has been removed.

An expired hold can still be confirmed if nobody else has taken the slot.

## Concurrency

Booking is a single conditional `UPDATE`; if it changes no rows, the API returns `409`.
Constraints in Postgres also prevent overlapping slots and a second confirmed booking.

The concurrency tests send 50 simultaneous HTTP requests to a live server, each with its own
thread and database connection. They wait until Postgres reports all 50 blocked at once before
releasing them. One test races the bare SQL `UPDATE` in the same way.

## Deploying

Serve the API over HTTPS only. Settings come from environment variables; `.env` files are ignored in
production, and the API refuses to start with missing or default secrets.

| Variable | Used by | Value |
|---|---|---|
| `APP_ENV` | both | `production`, which is the default |
| `DATABASE_URL` | both | Must use the role `dental_app`, with a password you choose |
| `JWT_SECRET` | API | At least 32 random characters, such as from `openssl rand -hex 32` |
| `CORS_ORIGINS` | API | Origins of the doctor app and other browser apps, comma-separated, `https` only |
| `DB_POOL_SIZE` | API | Database connections and worker threads per process, 20 by default |
| `FORWARDED_ALLOW_IPS` | API | Address of your proxy. Without it, every login seems to come from the proxy and shares its limit |
| `MIGRATION_DATABASE_URL` | commands | The owner of the tables. Do not give it to the API |

For each release, run `python -m alembic upgrade head`. The first time, and whenever the password in
`DATABASE_URL` changes, also run `python -m app.provision`, which sets that password on the role. Then
run `python -m app.create_owner` once for each clinic.

**Run `python -m app.top_up` every day on a schedule**, such as with cron or a scheduled container task,
and once after upgrading to the version that adds it. Without it, clinics run out of slots at the end of
their window. It needs both database URLs. It exits with status 1 if any doctor failed, after finishing
the others, so alert on that; running it again is always safe.

### The doctor app in production

`npm --prefix web ci`, then `npm --prefix web run build`, creates static files in `web/dist`.

**Serve the app and the API from one domain**, such as `https://app.example.com`. Send `/auth` and
`/clinics` to the API, and everything else to `web/dist`, falling back to `index.html`. With nginx:

```nginx
location ~ ^/(auth|clinics)(/|$) {
    proxy_pass http://api:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
}
location / {
    root /srv/web;
    try_files $uri /index.html;
    add_header Cache-Control "no-cache";
    add_header Content-Security-Policy "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'";
}
```

- Set `CORS_ORIGINS=https://app.example.com`. It is needed even on one domain, because the API checks the
  origin of every request that uses the login cookie. Set `FORWARDED_ALLOW_IPS` to the proxy's address.
- Do not move the API under a prefix such as `/api`: the cookie is only sent to `/auth`.
- **Two subdomains of one site** also work, such as `app.example.com` and `api.example.com`. Build with
  `VITE_API_URL=https://api.example.com`, and add that address to the policy as
  `connect-src 'self' https://api.example.com`. Different sites do not work: browsers would not send the
  cookie.
- Do not let a proxy or CDN cache `/auth` or `/clinics`.

## Known limitations

- **A lost connection can log someone out.** If a phone drops offline just as its login is renewed, the
  server may already have used up the old refresh token. The next attempt then looks like reuse, and they
  must log in again.
- **The app needs a connection.** Offline it opens, but shows no bookings, because it never stores any.

- **No password reset or change**, email verification or two-factor login. If a staff member forgets
  their password, the owner deletes the login and creates it again. An owner needs database access.
- **An email can be locked out on purpose** for 15 minutes, by 30 failed logins from several addresses.
- **One email works for one clinic only.** Adding a user reveals whether the email is already in use.
- **Only logins are rate-limited.** An agent key using many call IDs could hold many slots.
- **An agent key can cancel any booking in its clinic** if it has the booking ID. It cannot look up
  bookings.
- **`max_concurrent_calls` is stored but not enforced** until there is a voice agent.
- **A doctor with booking history cannot be deleted** or hidden. Remove their rules and block their slots.
- **The daily top-up needs a scheduler**, which this repository does not include.
- **Slots created before automatic generation count as custom**, because their origin was not recorded.
  Changing a rule does not remove them, so delete outdated ones by hand.
- **A slot that reopens after its rule changed can be booked until the next top-up**, such as when its
  booking is cancelled.
- **Days blocked before Phase 2a** cannot be undone with unblock-day. Reopen their slots one by one.
- **Phone checks cover the format only**, not whether the number exists.
- **`call_logs` is only a table.** Nothing writes to it yet.
- **The Compose file is for local development.** Its password is in the repository.
