"""forecasts by the hour

Revision ID: 20270101_35
Revises: 20270101_34
Create Date: 2027-01-01 22:30:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20270101_35"
down_revision = "20270101_34"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hourly_forecasts",
        sa.Column("place_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("condition", sa.String(length=16)),
        sa.Column("temp_c", sa.Double()),
        sa.Column("rain_mm", sa.Double()),
        sa.Column("rain_chance_pct", sa.Double()),
        sa.Column("wind_kmh", sa.Double()),
        sa.ForeignKeyConstraint(
            ["place_id"], ["forecast_places.id"], name=op.f("fk_hourly_forecasts_place_id_forecast_places"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("place_id", "source", "starts_at", name=op.f("pk_hourly_forecasts")),
    )


def downgrade() -> None:
    op.drop_table("hourly_forecasts")
