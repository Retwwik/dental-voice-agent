"""restricted role for the API, and row-level security

RLS does not apply to the tables' owner, which runs migrations and local commands. The three
lookup functions run as that owner because they are needed before the clinic is known.
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

ROLE = "dental_app"
CURRENT_CLINIC = "NULLIF(pg_catalog.current_setting('app.clinic_id', true), '')::uuid"

# No INSERT on clinics (create-owner does that) and no DELETE on bookings (they are cancelled).
GRANTS = {
    "clinics": "SELECT, UPDATE",
    "doctors": "SELECT, INSERT, UPDATE, DELETE",
    "availability_rules": "SELECT, INSERT, UPDATE, DELETE",
    "slots": "SELECT, INSERT, UPDATE, DELETE",
    "bookings": "SELECT, INSERT, UPDATE",
    "call_logs": "SELECT, INSERT, UPDATE",
    "users": "SELECT, INSERT, UPDATE, DELETE",
    "refresh_tokens": "SELECT, INSERT, UPDATE, DELETE",
    "api_keys": "SELECT, INSERT, UPDATE",
}

FUNCTIONS = {
    "auth_find_user(p_email text)": (
        "TABLE (id uuid, clinic_id uuid, password_hash text)",
        "SELECT u.id, u.clinic_id, u.password_hash FROM public.users u WHERE u.email = p_email AND u.is_active",
    ),
    "auth_find_refresh_token(p_hash text)": (
        "TABLE (clinic_id uuid, user_id uuid)",
        "SELECT t.clinic_id, t.user_id FROM public.refresh_tokens t WHERE t.token_hash = p_hash",
    ),
    "auth_find_api_key(p_hash text)": (
        "TABLE (id uuid, clinic_id uuid)",
        "SELECT k.id, k.clinic_id FROM public.api_keys k WHERE k.key_hash = p_hash AND k.revoked_at IS NULL",
    ),
}


def upgrade() -> None:
    # Roles belong to the whole server, so another database may have created it already.
    op.execute(f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} NOLOGIN;
            END IF;
        END $$
    """)
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    for table, privileges in GRANTS.items():
        column = "id" if table == "clinics" else "clinic_id"
        op.execute(f"GRANT {privileges} ON {table} TO {ROLE}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # Also checks new and changed rows, since there is no separate WITH CHECK.
        op.execute(f"CREATE POLICY one_clinic ON {table} TO {ROLE} USING ({column} = {CURRENT_CLINIC})")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON login_attempts TO {ROLE}")
    for signature, (returns, body) in FUNCTIONS.items():
        op.execute(
            f"CREATE FUNCTION {signature} RETURNS {returns} LANGUAGE sql STABLE SECURITY DEFINER"
            f" SET search_path = pg_catalog, public AS $$ {body} $$"
        )
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO {ROLE}")


def downgrade() -> None:
    """Leaves the role itself, which other databases may use."""
    for signature in FUNCTIONS:
        op.execute(f"DROP FUNCTION {signature}")
    op.execute(f"REVOKE ALL ON login_attempts FROM {ROLE}")
    for table in GRANTS:
        op.execute(f"DROP POLICY one_clinic ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {ROLE}")
