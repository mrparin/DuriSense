"""five-minute summaries of the sensor readings, and indexes that fit how readings are looked up

Stop mqtt-ingestor before this runs and start the new version afterwards: the previous version stores
readings without adding them to the summaries.

Revision ID: 20261228_17
Revises: 20261225_16
Create Date: 2026-12-28 23:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20261228_17"
down_revision = "20261225_16"
branch_labels = None
depends_on = None

SUMMARIZE = """
INSERT INTO reading_summaries (
    id, tenant_id, farm_id, station_id, plot_id, sensor_id, metric_key, bucket, unit, readings, normal_count,
    value_count, value_total, value_low, value_high, used_count, used_total, used_low, used_high,
    first_at, last_at, last_used_at
)
SELECT
    gen_random_uuid(), tenant_id, farm_id, station_id, plot_id, sensor_id, metric_key, bucket, max(unit), count(*),
    count(value) FILTER (WHERE quality IN ('valid', 'calculated')),
    count(value), coalesce(sum(value), 0), min(value), max(value),
    count(used), coalesce(sum(used), 0), min(used), max(used),
    min(observed_at), max(observed_at), max(observed_at) FILTER (WHERE used IS NOT NULL)
FROM (
    SELECT
        *,
        coalesce(normalized_value, raw_value) AS value,
        CASE WHEN quality NOT IN ('out_of_bounds', 'error', 'missing', 'suspect')
            THEN coalesce(normalized_value, raw_value) END AS used,
        CAST(floor(extract(epoch FROM observed_at) / 300) * 300 AS bigint) AS bucket
    FROM sensor_readings
) AS reading
GROUP BY tenant_id, farm_id, station_id, plot_id, sensor_id, metric_key, bucket
"""


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    moment = sa.DateTime(timezone=True)
    op.create_table(
        "reading_summaries",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("farm_id", uuid, sa.ForeignKey("farms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("station_id", uuid, sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plot_id", uuid, nullable=True),
        sa.Column("sensor_id", uuid, nullable=True),
        sa.Column("metric_key", sa.String(64), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("bucket", sa.BigInteger(), nullable=False),
        sa.Column("readings", sa.Integer(), nullable=False),
        sa.Column("normal_count", sa.Integer(), nullable=False),
        sa.Column("value_count", sa.Integer(), nullable=False),
        sa.Column("value_total", sa.Double(), nullable=False),
        sa.Column("value_low", sa.Double(), nullable=True),
        sa.Column("value_high", sa.Double(), nullable=True),
        sa.Column("used_count", sa.Integer(), nullable=False),
        sa.Column("used_total", sa.Double(), nullable=False),
        sa.Column("used_low", sa.Double(), nullable=True),
        sa.Column("used_high", sa.Double(), nullable=True),
        sa.Column("first_at", moment, nullable=False),
        sa.Column("last_at", moment, nullable=False),
        sa.Column("last_used_at", moment, nullable=True),
    )
    # Nothing may be stored between adding up what is there and the end of this migration.
    op.execute("LOCK TABLE sensor_readings IN SHARE MODE")
    op.execute(SUMMARIZE)
    op.create_index(
        "uq_reading_summaries_bucket", "reading_summaries",
        ["farm_id", "bucket", "station_id", "sensor_id", "metric_key", "plot_id"],
        unique=True, postgresql_nulls_not_distinct=True,
    )
    op.create_index("ix_reading_summaries_metric", "reading_summaries", ["farm_id", "metric_key", "bucket"])
    op.create_index("ix_reading_summaries_tenant_id", "reading_summaries", ["tenant_id"])
    op.create_index("ix_reading_summaries_station_id", "reading_summaries", ["station_id"])

    op.create_index("ix_readings_farm_time", "sensor_readings", ["farm_id", "observed_at"])
    op.create_index(
        "ix_readings_weather_metric_time", "sensor_readings",
        ["tenant_id", "farm_id", "station_id", "metric_key", "observed_at"],
        postgresql_where=sa.text("sensor_id IS NULL"),
    )
    op.drop_index("ix_readings_station_metric_time", table_name="sensor_readings")
    op.drop_index("ix_sensor_readings_farm_id", table_name="sensor_readings")
    op.drop_index("ix_sensor_readings_metric_key", table_name="sensor_readings")
    op.drop_index("ix_sensor_readings_tenant_id", table_name="sensor_readings")
    op.execute("ANALYZE reading_summaries")


def downgrade() -> None:
    op.create_index("ix_sensor_readings_tenant_id", "sensor_readings", ["tenant_id"])
    op.create_index("ix_sensor_readings_metric_key", "sensor_readings", ["metric_key"])
    op.create_index("ix_sensor_readings_farm_id", "sensor_readings", ["farm_id"])
    op.create_index(
        "ix_readings_station_metric_time", "sensor_readings",
        ["tenant_id", "farm_id", "station_id", "metric_key", "observed_at"],
    )
    op.drop_index("ix_readings_weather_metric_time", table_name="sensor_readings")
    op.drop_index("ix_readings_farm_time", table_name="sensor_readings")
    op.drop_table("reading_summaries")
