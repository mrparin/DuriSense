"""how much water the trees of a plot get and need

Revision ID: 20261229_23
Revises: 20261229_22
Create Date: 2026-12-29 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261229_23"
down_revision = "20261229_22"
branch_labels = None
depends_on = None

COLUMNS = {
    "canopy_width_m": (sa.Float(), 0.5, 30),
    "emitters_per_tree": (sa.Integer(), 1, 50),
    "emitter_lph": (sa.Float(), 1, 5000),
    "watering_minutes": (sa.Integer(), 1, 1440),
}


def upgrade() -> None:
    for name, (kind, low, high) in COLUMNS.items():
        op.add_column("plots", sa.Column(name, kind))
        op.create_check_constraint(
            op.f(f"ck_plots_{name}_range"), "plots", f"{name} IS NULL OR ({name} >= {low} AND {name} <= {high})",
        )


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_constraint(op.f(f"ck_plots_{name}_range"), "plots", type_="check")
        op.drop_column("plots", name)
