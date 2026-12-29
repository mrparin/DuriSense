"""calibration of a soil sensor for each value it measures

Records from before this keep an empty metric_key and go on counting for moisture, EC and pH together.

Revision ID: 20261229_26
Revises: 20261229_25
Create Date: 2026-12-29 23:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261229_26"
down_revision = "20261229_25"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("calibration_records", sa.Column("metric_key", sa.String(length=32)))


def downgrade() -> None:
    op.drop_column("calibration_records", "metric_key")
