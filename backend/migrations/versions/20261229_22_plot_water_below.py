"""a plot has its own limit for watering

Revision ID: 20261229_22
Revises: 20261229_21
Create Date: 2026-12-29 14:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261229_22"
down_revision = "20261229_21"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plots", sa.Column("water_below_pct", sa.Float()))
    op.create_check_constraint(
        op.f("ck_plots_water_below_range"), "plots",
        "water_below_pct IS NULL OR (water_below_pct >= 5 AND water_below_pct < 60)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_plots_water_below_range"), "plots", type_="check")
    op.drop_column("plots", "water_below_pct")
