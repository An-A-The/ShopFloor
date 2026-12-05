"""perf indexes: composite (machine_id, event_time) on machine_events

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28 00:00:00.000000
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_machine_events_machine_time",
        "machine_events",
        ["machine_id", "event_time"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_machine_events_machine_time", table_name="machine_events")
