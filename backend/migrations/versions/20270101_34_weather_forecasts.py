"""weather forecasts of the places that have a farm

Revision ID: 20270101_34
Revises: 20261231_33
Create Date: 2027-01-01 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20270101_34"
down_revision = "20261231_33"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forecast_places",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("province", sa.String(length=100), nullable=False),
        sa.Column("district", sa.String(length=100), nullable=False),
        sa.Column("subdistrict", sa.String(length=100), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=False),
        sa.Column("longitude", sa.Double(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forecast_places")),
        sa.UniqueConstraint("province", "district", "subdistrict", name=op.f("uq_forecast_places_province")),
    )
    op.create_table(
        "weather_forecasts",
        sa.Column("place_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("condition", sa.String(length=16)),
        sa.Column("temp_max_c", sa.Double()),
        sa.Column("temp_min_c", sa.Double()),
        sa.Column("rain_mm", sa.Double()),
        sa.Column("rain_chance_pct", sa.Double()),
        sa.Column("wind_max_kmh", sa.Double()),
        sa.ForeignKeyConstraint(
            ["place_id"], ["forecast_places.id"], name=op.f("fk_weather_forecasts_place_id_forecast_places"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("place_id", "source", "issued_on", "day", name=op.f("pk_weather_forecasts")),
    )


def downgrade() -> None:
    op.drop_table("weather_forecasts")
    op.drop_table("forecast_places")
