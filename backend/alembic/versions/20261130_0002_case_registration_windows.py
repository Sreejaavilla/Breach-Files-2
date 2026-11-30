"""Add case registration-window configuration.

Revision ID: 20261130_0002
Revises: 20261129_0001
Create Date: 2026-11-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261130_0002"
down_revision: Union[str, None] = "20261129_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "cases",
        sa.Column("registration_opens_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "cases",
        sa.Column("registration_closes_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "cases",
        sa.Column(
            "registration_override_open",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_cases_registration_window_order",
        "cases",
        "registration_opens_at IS NULL OR registration_closes_at IS NULL "
        "OR registration_opens_at <= registration_closes_at",
    )


def downgrade() -> None:
    op.drop_constraint("ck_cases_registration_window_order", "cases", type_="check")
    op.drop_column("cases", "registration_override_open")
    op.drop_column("cases", "registration_closes_at")
    op.drop_column("cases", "registration_opens_at")
