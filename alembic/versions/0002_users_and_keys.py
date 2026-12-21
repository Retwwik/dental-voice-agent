"""users, refresh tokens, API keys, login attempts, clinic settings, day block marker"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def created_at() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)


def upgrade() -> None:
    op.add_column("clinics", sa.Column("agent_name", sa.Text(), server_default="Assistant", nullable=False))
    op.add_column("clinics", sa.Column("languages", postgresql.ARRAY(sa.Text()), server_default="{en}", nullable=False))
    op.add_column("clinics", sa.Column("max_concurrent_calls", sa.SmallInteger(), server_default="1", nullable=False))
    op.create_check_constraint("ck_clinics_languages", "clinics", "cardinality(languages) > 0")
    op.create_check_constraint("ck_clinics_max_calls", "clinics", "max_concurrent_calls BETWEEN 1 AND 100")

    op.add_column("slots", sa.Column("day_block", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ck_slots_day_block",
        "slots",
        "day_block IS NULL OR (status = 'blocked' AND day_block IN ('filler', 'closed'))",
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        timestamp("tokens_revoked_at"),
        created_at(),
        sa.CheckConstraint("role IN ('owner', 'staff')", name="ck_users_role"),
        sa.CheckConstraint("email = lower(email)", name="ck_users_email_lowercase"),
        sa.ForeignKeyConstraint(
            ["clinic_id", "doctor_id"], ["doctors.clinic_id", "doctors.id"], name="fk_users_doctor"
        ),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("clinic_id", "id", name="uq_users_clinic_id_id"),
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        created_at(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        timestamp("used_at"),
        timestamp("revoked_at"),
        sa.ForeignKeyConstraint(
            ["clinic_id", "user_id"],
            ["users.clinic_id", "users.id"],
            name="fk_refresh_tokens_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_hash"),
    )
    op.create_index("ix_refresh_tokens_user", "refresh_tokens", ["clinic_id", "user_id"])
    op.create_index("ix_refresh_tokens_family", "refresh_tokens", ["family_id"])
    op.create_table(
        "api_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), nullable=False),
        sa.Column("key_hash", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        created_at(),
        timestamp("last_used_at"),
        timestamp("revoked_at"),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key_hash", name="uq_api_keys_hash"),
    )
    op.create_index("ix_api_keys_clinic", "api_keys", ["clinic_id"])
    op.create_table(
        "login_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email_hash", sa.Text(), nullable=False),
        sa.Column("ip", sa.Text(), nullable=False),
        created_at(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_login_attempts_email", "login_attempts", ["email_hash", "created_at"])
    op.create_index("ix_login_attempts_ip", "login_attempts", ["ip", "created_at"])
    op.create_index("ix_login_attempts_created", "login_attempts", ["created_at"])


def downgrade() -> None:
    op.drop_table("login_attempts")
    op.drop_table("api_keys")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
    op.drop_constraint("ck_slots_day_block", "slots")
    op.drop_column("slots", "day_block")
    op.drop_constraint("ck_clinics_max_calls", "clinics")
    op.drop_constraint("ck_clinics_languages", "clinics")
    op.drop_column("clinics", "max_concurrent_calls")
    op.drop_column("clinics", "languages")
    op.drop_column("clinics", "agent_name")
