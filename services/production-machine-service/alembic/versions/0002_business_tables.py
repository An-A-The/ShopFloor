"""business tables: production_lines, machines, shifts, machine_events, machine_states, downtime_periods, machine_severity_config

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
    op.execute("CREATE TYPE line_status_enum AS ENUM ('ACTIVE', 'INACTIVE', 'MAINTENANCE')")
    op.execute("CREATE TYPE machine_status_enum AS ENUM ('ACTIVE', 'INACTIVE', 'DECOMMISSIONED')")

    op.create_table(
        "production_lines",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM("ACTIVE", "INACTIVE", "MAINTENANCE", name="line_status_enum", create_type=False),
            nullable=False,
            server_default="ACTIVE",
        ),
        sa.Column("ideal_cycle_time_seconds", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_production_lines_plant_id", "production_lines", ["plant_id"])

    op.create_table(
        "machines",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("machine_type", sa.String(100), nullable=False),
        sa.Column("serial_number", sa.String(255), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM("ACTIVE", "INACTIVE", "DECOMMISSIONED", name="machine_status_enum", create_type=False),
            nullable=False,
            server_default="ACTIVE",
        ),
        sa.Column("ideal_cycle_time_seconds", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["line_id"], ["production_lines.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_machines_line_id", "machines", ["line_id"])
    op.create_index("ix_machines_plant_id", "machines", ["plant_id"])

    op.create_table(
        "shifts",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("shift_start", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("shift_end", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("scheduled_break_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["line_id"], ["production_lines.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shifts_line_id", "shifts", ["line_id"])
    op.create_index("ix_shifts_plant_id", "shifts", ["plant_id"])

    op.create_table(
        "machine_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("new_state", sa.String(50), nullable=True),
        sa.Column("previous_state", sa.String(50), nullable=True),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("operator_id", sa.String(255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("downtime_reason_code", sa.String(100), nullable=True),
        sa.Column("downtime_category", sa.String(100), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_machine_events_machine_id", "machine_events", ["machine_id"])
    op.create_index("ix_machine_events_line_id", "machine_events", ["line_id"])
    op.create_index("ix_machine_events_event_time", "machine_events", ["event_time"])

    op.create_table(
        "machine_states",
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("current_state", sa.String(50), nullable=False, server_default="IDLE"),
        sa.Column("last_applied_event_id", sa.UUID(), nullable=True),
        sa.Column("last_applied_event_time", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("last_applied_event_created_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("state_entered_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "current_state IN ('RUNNING', 'IDLE', 'STOPPED', 'FAULT')",
            name="ck_machine_states_state",
        ),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"]),
        sa.PrimaryKeyConstraint("machine_id"),
    )

    op.create_table(
        "downtime_periods",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("start_event_id", sa.UUID(), nullable=False),
        sa.Column("end_event_id", sa.UUID(), nullable=True),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("ended_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("downtime_reason_code", sa.String(100), nullable=True),
        sa.Column("downtime_category", sa.String(100), nullable=True),
        sa.Column("severity", sa.String(50), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_downtime_periods_machine_id", "downtime_periods", ["machine_id"])
    op.create_index(
        "ix_downtime_periods_open",
        "downtime_periods",
        ["machine_id"],
        postgresql_where=sa.text("ended_at IS NULL"),
    )

    op.create_table(
        "machine_severity_config",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("reason_code", sa.String(100), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("severity", sa.String(50), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reason_code", name="uq_machine_severity_config_reason_code"),
    )


def downgrade() -> None:
    op.drop_table("machine_severity_config")
    op.drop_index("ix_downtime_periods_open", table_name="downtime_periods")
    op.drop_index("ix_downtime_periods_machine_id", table_name="downtime_periods")
    op.drop_table("downtime_periods")
    op.drop_table("machine_states")
    op.drop_index("ix_machine_events_event_time", table_name="machine_events")
    op.drop_index("ix_machine_events_line_id", table_name="machine_events")
    op.drop_index("ix_machine_events_machine_id", table_name="machine_events")
    op.drop_table("machine_events")
    op.drop_index("ix_shifts_plant_id", table_name="shifts")
    op.drop_index("ix_shifts_line_id", table_name="shifts")
    op.drop_table("shifts")
    op.drop_index("ix_machines_plant_id", table_name="machines")
    op.drop_index("ix_machines_line_id", table_name="machines")
    op.drop_table("machines")
    op.drop_index("ix_production_lines_plant_id", table_name="production_lines")
    op.drop_table("production_lines")
    op.execute("DROP TYPE IF EXISTS machine_status_enum")
    op.execute("DROP TYPE IF EXISTS line_status_enum")
