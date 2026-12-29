"""alerts that carry the advice on watering a plot

Revision ID: 20261230_28
Revises: 20261229_27
Create Date: 2026-12-30 06:30:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261230_28"
down_revision = "20261229_27"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("alert_events", sa.Column("watering_notice", sa.String(length=24)))


def downgrade() -> None:
    op.drop_column("alert_events", "watering_notice")
