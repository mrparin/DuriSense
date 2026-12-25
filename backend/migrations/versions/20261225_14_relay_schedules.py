"""weekly on/off times for relay channels

Revision ID: 20261225_14
Revises: 20260826_13
Create Date: 2026-12-25 22:30:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20261225_14"
down_revision = "20260826_13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    op.create_table(
        "relay_schedules",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("farm_id", uuid, sa.ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("channel_id", uuid, sa.ForeignKey("relay_channels.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("start_time", sa.String(5), nullable=False),
        sa.Column("end_time", sa.String(5), nullable=False),
        sa.Column("days", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_error", sa.String(255), nullable=True),
        sa.Column("updated_by_id", uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.add_column("relay_commands", sa.Column("schedule_id", uuid, nullable=True))
    op.create_foreign_key(
        "fk_relay_commands_schedule_id_relay_schedules", "relay_commands", "relay_schedules",
        ["schedule_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_relay_commands_schedule_id", "relay_commands", ["schedule_id"])


def downgrade() -> None:
    op.drop_index("ix_relay_commands_schedule_id", table_name="relay_commands")
    op.drop_constraint("fk_relay_commands_schedule_id_relay_schedules", "relay_commands", type_="foreignkey")
    op.drop_column("relay_commands", "schedule_id")
    op.drop_table("relay_schedules")
