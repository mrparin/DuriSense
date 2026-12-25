"""alerts for planned relay runs that did not switch on

Revision ID: 20261225_15
Revises: 20261225_14
Create Date: 2026-12-25 23:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20261225_15"
down_revision = "20261225_14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("relay_schedules", sa.Column("last_run_reported_at", sa.DateTime(timezone=True), nullable=True))
    # Runs from before this version are history, not news.
    op.execute("UPDATE relay_schedules SET last_run_reported_at = last_run_at")

    op.alter_column("alert_events", "rule_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column("alert_events", sa.Column("relay_schedule_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_alert_events_relay_schedule_id_relay_schedules", "alert_events", "relay_schedules",
        ["relay_schedule_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_alert_events_relay_schedule_id", "alert_events", ["relay_schedule_id"])


def downgrade() -> None:
    op.drop_index("ix_alert_events_relay_schedule_id", table_name="alert_events")
    op.drop_constraint("fk_alert_events_relay_schedule_id_relay_schedules", "alert_events", type_="foreignkey")
    op.drop_column("alert_events", "relay_schedule_id")
    # The previous version cannot store or show an alert without a rule.
    op.execute("DELETE FROM alert_events WHERE rule_id IS NULL")
    op.alter_column("alert_events", "rule_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
    op.drop_column("relay_schedules", "last_run_reported_at")
