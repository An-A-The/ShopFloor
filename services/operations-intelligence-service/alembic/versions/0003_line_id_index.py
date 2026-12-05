"""perf indexes: line_id on machine_status_snapshots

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
        "ix_machine_status_snapshots_line_id",
        "machine_status_snapshots",
        ["line_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_machine_status_snapshots_line_id", table_name="machine_status_snapshots")
