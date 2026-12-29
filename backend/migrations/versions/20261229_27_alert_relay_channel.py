"""alerts for relay channels that are not confirmed off

Revision ID: 20261229_27
Revises: 20261229_26
Create Date: 2026-12-29 23:30:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261229_27"
down_revision = "20261229_26"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("alert_events", sa.Column("relay_channel_id", sa.Uuid()))
    op.create_foreign_key(
        op.f("fk_alert_events_relay_channel_id_relay_channels"), "alert_events", "relay_channels",
        ["relay_channel_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(op.f("ix_alert_events_relay_channel_id"), "alert_events", ["relay_channel_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_alert_events_relay_channel_id"), table_name="alert_events")
    op.drop_constraint(op.f("fk_alert_events_relay_channel_id_relay_channels"), "alert_events", type_="foreignkey")
    op.drop_column("alert_events", "relay_channel_id")
