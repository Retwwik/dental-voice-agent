"""automatic slot generation: which slots came from rules, the rolling window and its progress"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing slots could be custom ones, so they stay false and are never removed automatically.
    op.add_column("slots", sa.Column("from_rule", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("clinics", sa.Column("slot_window_weeks", sa.SmallInteger(), server_default="8", nullable=False))
    op.create_check_constraint("ck_clinics_slot_window", "clinics", "slot_window_weeks BETWEEN 1 AND 26")
    op.add_column("doctors", sa.Column("slots_generated_to", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("doctors", "slots_generated_to")
    op.drop_constraint("ck_clinics_slot_window", "clinics")
    op.drop_column("clinics", "slot_window_weeks")
    op.drop_column("slots", "from_rule")
