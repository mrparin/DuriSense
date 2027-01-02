"""warnings of heavy rain and strong wind

Revision ID: 20270102_36
Revises: 20270101_35
Create Date: 2027-01-02 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20270102_36"
down_revision = "20270101_35"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("weather_forecasts", sa.Column("gust_max_kmh", sa.Double()))
    op.add_column("hourly_forecasts", sa.Column("gust_kmh", sa.Double()))
    op.add_column("alert_events", sa.Column("weather_notice", sa.String(length=24)))
    op.add_column("alert_events", sa.Column("notice_day", sa.Date()))
    op.add_column("farms", sa.Column("warn_heavy_rain", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("farms", sa.Column("warn_strong_wind", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    op.drop_column("farms", "warn_strong_wind")
    op.drop_column("farms", "warn_heavy_rain")
    op.drop_column("alert_events", "notice_day")
    op.drop_column("alert_events", "weather_notice")
    op.drop_column("hourly_forecasts", "gust_kmh")
    op.drop_column("weather_forecasts", "gust_max_kmh")
