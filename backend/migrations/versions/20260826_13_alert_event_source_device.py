"""track which device raised an alert event

Revision ID: 20260826_13
Revises: 20260825_12
Create Date: 2026-08-26 09:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20260826_13"
down_revision = "20260825_12"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("alert_events", sa.Column("source_device_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_alert_events_source_device_id_devices", "alert_events", "devices",
        ["source_device_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_alert_events_source_device_id", "alert_events", ["source_device_id"])


def downgrade() -> None:
    op.drop_index("ix_alert_events_source_device_id", table_name="alert_events")
    op.drop_constraint("fk_alert_events_source_device_id_devices", "alert_events", type_="foreignkey")
    op.drop_column("alert_events", "source_device_id")
