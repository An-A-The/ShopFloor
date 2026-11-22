"""add analytics tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-22 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "machine_status_snapshots",
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("current_state", sa.Text(), nullable=False),
        sa.Column("state_entered_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("machine_id"),
    )

    op.create_table(
        "machine_downtime_records",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("source_event_id", sa.Text(), nullable=False),
        sa.Column("downtime_reason_code", sa.Text(), nullable=True),
        sa.Column("downtime_category", sa.Text(), nullable=True),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("ended_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_event_id", name="uq_mdr_source_event_id"),
    )
    op.create_index("ix_machine_downtime_machine_started", "machine_downtime_records", ["machine_id", "started_at"])
    op.create_index("ix_machine_downtime_line_started", "machine_downtime_records", ["line_id", "started_at"])

    op.create_table(
        "production_counts",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("source_batch_id", sa.Text(), nullable=False),
        sa.Column("source_event_id", sa.Text(), nullable=False),
        sa.Column("inspection_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("total_inspected", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("total_conforming", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("total_nonconforming", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_event_id", name="uq_pc_source_event_id"),
    )
    op.create_index("ix_production_counts_machine_time", "production_counts", ["machine_id", "inspection_time"])
    op.create_index("ix_production_counts_line_time", "production_counts", ["line_id", "inspection_time"])


def downgrade() -> None:
    op.drop_index("ix_production_counts_line_time", table_name="production_counts")
    op.drop_index("ix_production_counts_machine_time", table_name="production_counts")
    op.drop_table("production_counts")
    op.drop_index("ix_machine_downtime_line_started", table_name="machine_downtime_records")
    op.drop_index("ix_machine_downtime_machine_started", table_name="machine_downtime_records")
    op.drop_table("machine_downtime_records")
    op.drop_table("machine_status_snapshots")
