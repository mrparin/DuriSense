"""alerts for low batteries, and whether the daily backups work

Revision ID: 20261230_31
Revises: 20261230_30
Create Date: 2026-12-30 15:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261230_31"
down_revision = "20261230_30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("alert_events", sa.Column("device_notice", sa.String(length=24)))
    op.add_column("device_health_history", sa.Column("battery_ok", sa.Boolean()))
    op.create_table(
        "backup_status",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
        sa.Column("last_backup_at", sa.DateTime(timezone=True)),
        sa.Column("last_test_at", sa.DateTime(timezone=True)),
        sa.Column("failing_since", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("alerted_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_backup_status")),
    )


def downgrade() -> None:
    op.drop_table("backup_status")
    op.drop_column("device_health_history", "battery_ok")
    op.drop_column("alert_events", "device_notice")
