"""business tables: inspection_batches, inspection_records, nonconformance_records

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-22 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "inspection_batches",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("work_order_id", sa.UUID(), nullable=False),
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(50), nullable=False, server_default="OPEN"),
        sa.Column("total_inspected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_conforming", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_nonconforming", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("opened_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("closed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('OPEN', 'CLOSED')", name="ck_inspection_batches_status"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_inspection_batches_work_order_id", "inspection_batches", ["work_order_id"])
    op.create_index("ix_inspection_batches_machine_id", "inspection_batches", ["machine_id"])
    op.create_index("ix_inspection_batches_line_id", "inspection_batches", ["line_id"])
    op.create_index("ix_inspection_batches_plant_id", "inspection_batches", ["plant_id"])

    op.create_table(
        "inspection_records",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("batch_id", sa.UUID(), nullable=False),
        sa.Column("work_order_id", sa.UUID(), nullable=False),
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("inspected_quantity", sa.Integer(), nullable=False),
        sa.Column("conforming_quantity", sa.Integer(), nullable=False),
        sa.Column("nonconforming_quantity", sa.Integer(), nullable=False),
        sa.Column("inspection_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("inspector_id", sa.String(255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "inspected_quantity = conforming_quantity + nonconforming_quantity",
            name="ck_inspection_records_quantity_sum",
        ),
        sa.ForeignKeyConstraint(["batch_id"], ["inspection_batches.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_inspection_records_batch_id", "inspection_records", ["batch_id"])
    op.create_index("ix_inspection_records_work_order_id", "inspection_records", ["work_order_id"])

    op.create_table(
        "nonconformance_records",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("inspection_record_id", sa.UUID(), nullable=False),
        sa.Column("work_order_id", sa.UUID(), nullable=False),
        sa.Column("machine_id", sa.UUID(), nullable=False),
        sa.Column("line_id", sa.UUID(), nullable=False),
        sa.Column("plant_id", sa.UUID(), nullable=False),
        sa.Column("defect_code", sa.String(100), nullable=False),
        sa.Column("defect_category", sa.String(100), nullable=False),
        sa.Column("severity", sa.String(50), nullable=False),
        sa.Column("quantity_affected", sa.Integer(), nullable=False),
        sa.Column("detected_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("status", sa.String(50), nullable=False, server_default="OPEN"),
        sa.Column("disposition_outcome", sa.String(100), nullable=True),
        sa.Column("disposition_notes", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(255), nullable=True),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("dispositioned_by", sa.String(255), nullable=True),
        sa.Column("dispositioned_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('OPEN', 'UNDER_REVIEW', 'DISPOSITIONED')",
            name="ck_nonconformance_records_status",
        ),
        sa.CheckConstraint(
            "severity IN ('CRITICAL', 'MAJOR', 'MINOR', 'OBSERVATION')",
            name="ck_nonconformance_records_severity",
        ),
        sa.ForeignKeyConstraint(["inspection_record_id"], ["inspection_records.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_nonconformance_records_inspection_record_id",
        "nonconformance_records",
        ["inspection_record_id"],
    )
    op.create_index(
        "ix_nonconformance_records_work_order_id",
        "nonconformance_records",
        ["work_order_id"],
    )
    op.create_index(
        "ix_nonconformance_records_status",
        "nonconformance_records",
        ["status"],
        postgresql_where=sa.text("status != 'DISPOSITIONED'"),
    )


def downgrade() -> None:
    op.drop_index("ix_nonconformance_records_status", table_name="nonconformance_records")
    op.drop_index("ix_nonconformance_records_work_order_id", table_name="nonconformance_records")
    op.drop_index(
        "ix_nonconformance_records_inspection_record_id",
        table_name="nonconformance_records",
    )
    op.drop_table("nonconformance_records")
    op.drop_index("ix_inspection_records_work_order_id", table_name="inspection_records")
    op.drop_index("ix_inspection_records_batch_id", table_name="inspection_records")
    op.drop_table("inspection_records")
    op.drop_index("ix_inspection_batches_plant_id", table_name="inspection_batches")
    op.drop_index("ix_inspection_batches_line_id", table_name="inspection_batches")
    op.drop_index("ix_inspection_batches_machine_id", table_name="inspection_batches")
    op.drop_index("ix_inspection_batches_work_order_id", table_name="inspection_batches")
    op.drop_table("inspection_batches")
