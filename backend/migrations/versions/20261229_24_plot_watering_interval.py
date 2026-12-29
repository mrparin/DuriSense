"""how many days apart a plot is watered

Revision ID: 20261229_24
Revises: 20261229_23
Create Date: 2026-12-29 20:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261229_24"
down_revision = "20261229_23"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plots", sa.Column("watering_every_days", sa.Integer()))
    op.create_check_constraint(
        op.f("ck_plots_watering_every_days_range"), "plots",
        "watering_every_days IS NULL OR (watering_every_days >= 1 AND watering_every_days <= 30)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_plots_watering_every_days_range"), "plots", type_="check")
    op.drop_column("plots", "watering_every_days")
