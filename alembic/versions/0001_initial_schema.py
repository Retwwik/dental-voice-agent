"""initial schema"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Lets the slots exclusion constraint compare doctor_id inside a GiST index.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "clinics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("timezone", sa.Text(), server_default="Asia/Kolkata", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "doctors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "id", name="uq_doctors_clinic_id_id"),
    )
    op.create_table(
        "availability_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("slot_minutes", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("end_time > start_time", name="ck_availability_rules_times"),
        sa.CheckConstraint("slot_minutes BETWEEN 5 AND 480", name="ck_availability_rules_minutes"),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name="ck_availability_rules_weekday"),
        sa.ForeignKeyConstraint(
            ["clinic_id", "doctor_id"],
            ["doctors.clinic_id", "doctors.id"],
            name="fk_availability_rules_doctor",
        ),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_availability_rules_doctor",
        "availability_rules",
        ["clinic_id", "doctor_id"],
        unique=False,
    )
    op.create_table(
        "slots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("start_ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), server_default="available", nullable=False),
        sa.Column("hold_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hold_token", sa.Uuid(), nullable=True),
        sa.Column("held_by_call_id", sa.Text(), nullable=True),
        sa.Column("block_on_cancel", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        postgresql.ExcludeConstraint(
            (sa.column("doctor_id"), "="),
            (sa.text("tstzrange(start_ts, end_ts)"), "&&"),
            using="gist",
            name="ex_slots_no_overlap",
        ),
        sa.CheckConstraint(
            "status <> 'held' OR (hold_token IS NOT NULL AND hold_expires_at IS NOT NULL AND held_by_call_id IS NOT NULL)",
            name="ck_slots_held_fields",
        ),
        sa.CheckConstraint(
            "status IN ('available', 'held', 'booked', 'blocked')", name="ck_slots_status"
        ),
        sa.CheckConstraint("end_ts > start_ts", name="ck_slots_times"),
        sa.ForeignKeyConstraint(
            ["clinic_id", "doctor_id"], ["doctors.clinic_id", "doctors.id"], name="fk_slots_doctor"
        ),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "doctor_id", "id", name="uq_slots_clinic_doctor_id"),
    )
    op.create_index("ix_slots_clinic_start", "slots", ["clinic_id", "start_ts"], unique=False)
    op.create_index(
        "uq_slots_one_hold_per_call",
        "slots",
        ["clinic_id", "held_by_call_id"],
        unique=True,
        postgresql_where=sa.text("status = 'held'"),
    )
    op.create_table(
        "bookings",
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("slot_id", sa.Uuid(), nullable=False),
        sa.Column("patient_name", sa.Text(), nullable=False),
        sa.Column("patient_phone", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="confirmed", nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "patient_phone ~ '^\\+[1-9][0-9]{6,14}$'", name="ck_bookings_phone_e164"
        ),
        sa.CheckConstraint("status IN ('confirmed', 'cancelled')", name="ck_bookings_status"),
        sa.ForeignKeyConstraint(
            ["clinic_id", "doctor_id", "slot_id"],
            ["slots.clinic_id", "slots.doctor_id", "slots.id"],
            name="fk_bookings_slot",
        ),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.id"],
        ),
        sa.PrimaryKeyConstraint("booking_id"),
        sa.UniqueConstraint("clinic_id", "booking_id", name="uq_bookings_clinic_booking"),
    )
    op.create_index("ix_bookings_doctor", "bookings", ["clinic_id", "doctor_id"], unique=False)
    op.create_index("ix_bookings_slot", "bookings", ["slot_id"], unique=False)
    op.create_index(
        "uq_bookings_one_confirmed_per_slot",
        "bookings",
        ["slot_id"],
        unique=True,
        postgresql_where=sa.text("status = 'confirmed'"),
    )
    op.create_table(
        "call_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), nullable=False),
        sa.Column("call_id", sa.Text(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=True),
        sa.Column("language", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["clinic_id", "booking_id"],
            ["bookings.clinic_id", "bookings.booking_id"],
            name="fk_call_logs_booking",
        ),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "call_id", name="uq_call_logs_clinic_call"),
    )


def downgrade() -> None:
    op.drop_table("call_logs")
    op.drop_index(
        "uq_bookings_one_confirmed_per_slot",
        table_name="bookings",
        postgresql_where=sa.text("status = 'confirmed'"),
    )
    op.drop_index("ix_bookings_slot", table_name="bookings")
    op.drop_index("ix_bookings_doctor", table_name="bookings")
    op.drop_table("bookings")
    op.drop_index(
        "uq_slots_one_hold_per_call",
        table_name="slots",
        postgresql_where=sa.text("status = 'held'"),
    )
    op.drop_index("ix_slots_clinic_start", table_name="slots")
    op.drop_table("slots")
    op.drop_index("ix_availability_rules_doctor", table_name="availability_rules")
    op.drop_table("availability_rules")
    op.drop_table("doctors")
    op.drop_table("clinics")
