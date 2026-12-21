"""bookings keep their own times, and cancelled ones can outlive their slot"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bookings", sa.Column("start_ts", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("end_ts", sa.DateTime(timezone=True), nullable=True))
    # The slot's present time. If it was moved after a cancellation, the original time is not known.
    op.execute(
        "UPDATE bookings SET start_ts = slots.start_ts, end_ts = slots.end_ts"
        " FROM slots WHERE slots.id = bookings.slot_id AND slots.clinic_id = bookings.clinic_id"
    )
    op.alter_column("bookings", "start_ts", nullable=False)
    op.alter_column("bookings", "end_ts", nullable=False)
    op.create_check_constraint("ck_bookings_times", "bookings", "end_ts > start_ts")

    op.alter_column("bookings", "slot_id", nullable=True)
    op.create_check_constraint(
        "ck_bookings_confirmed_slot", "bookings", "status = 'cancelled' OR slot_id IS NOT NULL"
    )
    # fk_bookings_slot checks nothing once slot_id is NULL.
    op.create_foreign_key(
        "fk_bookings_doctor", "bookings", "doctors", ["clinic_id", "doctor_id"], ["clinic_id", "id"]
    )


def downgrade() -> None:
    """Fails, changing nothing, if a cancelled booking's slot has been removed."""
    op.alter_column("bookings", "slot_id", nullable=False)
    op.drop_constraint("fk_bookings_doctor", "bookings")
    op.drop_constraint("ck_bookings_confirmed_slot", "bookings")
    op.drop_constraint("ck_bookings_times", "bookings")
    op.drop_column("bookings", "end_ts")
    op.drop_column("bookings", "start_ts")
