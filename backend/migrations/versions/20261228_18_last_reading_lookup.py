"""indexes to find out when a station or sensor last sent something

Revision ID: 20261228_18
Revises: 20261228_17
Create Date: 2026-12-28 23:30:00.000000

"""
from alembic import op

# revision identifiers, used by Alembic.
revision = "20261228_18"
down_revision = "20261228_17"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_reading_summaries_station_time", "reading_summaries", ["station_id", "bucket"])
    op.create_index("ix_reading_summaries_sensor_time", "reading_summaries", ["sensor_id", "bucket"])
    op.drop_index("ix_reading_summaries_station_id", table_name="reading_summaries")


def downgrade() -> None:
    op.create_index("ix_reading_summaries_station_id", "reading_summaries", ["station_id"])
    op.drop_index("ix_reading_summaries_sensor_time", table_name="reading_summaries")
    op.drop_index("ix_reading_summaries_station_time", table_name="reading_summaries")
