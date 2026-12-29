"""growth stage of the trees of a plot

Revision ID: 20261229_25
Revises: 20261229_24
Create Date: 2026-12-29 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261229_25"
down_revision = "20261229_24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plots", sa.Column("growth_stage", sa.String(length=24)))
    op.add_column("plots", sa.Column("growth_stage_since", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("plots", "growth_stage_since")
    op.drop_column("plots", "growth_stage")
