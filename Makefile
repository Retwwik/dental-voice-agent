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

# Stop Postgres; data is kept in the pgdata volume.
down:
	docker compose down
