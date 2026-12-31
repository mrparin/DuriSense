"""next calibration date, sensors per station, relay wiring, and requests to delete an account

Revision ID: 20261231_32
Revises: 20261230_31
Create Date: 2026-12-31 11:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261231_32"
down_revision = "20261230_31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("calibration_records", sa.Column("next_due_on", sa.Date()))
    with op.batch_alter_table("weather_stations") as batch:
        batch.add_column(sa.Column("max_soil_sensors", sa.Integer()))
        batch.create_check_constraint(
            op.f("ck_weather_stations_max_soil_sensors_range"),
            "max_soil_sensors IS NULL OR (max_soil_sensors >= 1 AND max_soil_sensors <= 247)",
        )
    op.add_column("relay_channels", sa.Column("contact_mode", sa.String(length=2), server_default="NO", nullable=False))
    op.add_column("relay_channels", sa.Column("power_on_state", sa.String(length=8), server_default="OFF", nullable=False))
    op.create_table(
        "account_deletion_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=500)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("completed_by_id", sa.Uuid()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_account_deletion_requests_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["completed_by_id"], ["users.id"], name=op.f("fk_account_deletion_requests_completed_by_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_deletion_requests")),
    )
    op.create_index(
        "uq_account_deletion_requests_open", "account_deletion_requests", ["user_id"], unique=True,
        postgresql_where=sa.text("cancelled_at IS NULL AND completed_at IS NULL"),
        sqlite_where=sa.text("cancelled_at IS NULL AND completed_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("account_deletion_requests")
    op.drop_column("relay_channels", "power_on_state")
    op.drop_column("relay_channels", "contact_mode")
    with op.batch_alter_table("weather_stations") as batch:
        batch.drop_constraint(op.f("ck_weather_stations_max_soil_sensors_range"), type_="check")
        batch.drop_column("max_soil_sensors")
    op.drop_column("calibration_records", "next_due_on")
