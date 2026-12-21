# Paths are quoted so recipes work under both sh and cmd.exe.
ifeq ($(OS),Windows_NT)
  BOOTSTRAP := py -3.12
  PY := ".venv/Scripts/python.exe"
else
  BOOTSTRAP := python3.12
  PY := ".venv/bin/python"
endif

# The app assumes production unless told otherwise.
export APP_ENV ?= development

.PHONY: install db up migrate seed create-owner top-up-slots run test lint down
.PHONY: web web-https web-cert web-check web-types e2e

install: .venv/pyvenv.cfg

.venv/pyvenv.cfg: pyproject.toml
	$(BOOTSTRAP) -m venv .venv
	$(PY) -m pip install -q -e .[dev]
	$(PY) -c "import os; os.utime('.venv/pyvenv.cfg')"

db:
	docker compose up -d --wait db

# Start Postgres and apply migrations.
up: install db migrate

migrate: install
	$(PY) -m alembic upgrade head
	$(PY) -m app.provision

seed: install
	$(PY) -m app.seed

# Asks for the details, or reads CLINIC_NAME, OWNER_EMAIL and OWNER_PASSWORD.
create-owner: install
	$(PY) -m app.create_owner

# Extend every clinic's slots to the end of its rolling window. Safe to rerun.
top-up-slots: install
	$(PY) -m app.top_up

run: install
	$(PY) -m uvicorn app.main:app --reload

test: install db
	$(PY) -m pytest

lint: install
	$(PY) -m ruff check .

# The doctor app, in web/. `make run` must be running too.
web/node_modules/.package-lock.json: web/package-lock.json
	npm --prefix web ci

web: web/node_modules/.package-lock.json
	npm --prefix web run dev

# The installable build, over HTTPS and open to the local network, to try on a phone. See the README.
web-https: export WEB_HTTPS = 1
web-https: web/node_modules/.package-lock.json
	npm --prefix web run build
	npm --prefix web run preview -- --host

# HOST is this computer's address on the network, such as 192.168.1.20.
web-cert: install
	$(if $(HOST),,$(error set HOST, such as make web-cert HOST=192.168.1.20))
	$(PY) -c "import os; os.makedirs('web/.cert', exist_ok=True)"
	mkcert -cert-file web/.cert/cert.pem -key-file web/.cert/key.pem localhost 127.0.0.1 $(HOST)

web-check: web/node_modules/.package-lock.json
	npm --prefix web run lint
	npm --prefix web run typecheck
	npm --prefix web run test
	npm --prefix web run build

# Update the app's API types. Run it after changing an endpoint.
web-types: install web/node_modules/.package-lock.json
	$(PY) web/scripts/openapi.py
	npm --prefix web run types

# End-to-end tests, in a real browser against the real API, on the dental_e2e database.
e2e: install db web/node_modules/.package-lock.json
	cd web && npx playwright install chromium && npx playwright test

# Stop Postgres; data is kept in the pgdata volume.
down:
	docker compose down
