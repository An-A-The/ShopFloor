"""add disposition_outcome not-null check when DISPOSITIONED

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-22 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_nonconformance_disposition_outcome_required",
        "nonconformance_records",
        "status != 'DISPOSITIONED' OR disposition_outcome IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_nonconformance_disposition_outcome_required",
        "nonconformance_records",
        type_="check",
    )
