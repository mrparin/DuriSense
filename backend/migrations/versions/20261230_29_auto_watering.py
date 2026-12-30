"""plots that the system waters by itself

Revision ID: 20261230_29
Revises: 20261230_28
Create Date: 2026-12-30 09:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20261230_29"
down_revision = "20261230_28"
branch_labels = None
depends_on = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    op.create_table(
        "auto_waterings",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("farm_id", uuid, sa.ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("plot_id", uuid, sa.ForeignKey("plots.id", ondelete="CASCADE"), nullable=False, index=True, unique=True),
        sa.Column("channel_id", uuid, sa.ForeignKey("relay_channels.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("max_minutes", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("stop_reason", sa.String(255), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_command_id", uuid, sa.ForeignKey("relay_commands.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("last_run_state", sa.String(16), nullable=True),
        sa.Column("last_run_minutes", sa.Integer(), nullable=True),
        sa.Column("last_run_from_pct", sa.Float(), nullable=True),
        sa.Column("last_run_to_pct", sa.Float(), nullable=True),
        sa.Column("updated_by_id", uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("auto_waterings")
