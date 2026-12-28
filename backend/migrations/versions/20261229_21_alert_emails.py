"""alerts are sent by e-mail

Revision ID: 20261229_21
Revises: 20261229_20
Create Date: 2026-12-29 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261229_21"
down_revision = "20261229_20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("alert_events", sa.Column("recipients_assigned_at", sa.DateTime(timezone=True)))
    # Alerts from before this release are not sent.
    op.execute("UPDATE alert_events SET recipients_assigned_at = now()")
    op.create_index(
        "ix_alert_events_without_recipients", "alert_events", ["created_at"],
        postgresql_where=sa.text("recipients_assigned_at IS NULL"),
    )
    op.create_table(
        "alert_emails",
        sa.Column("event_id", sa.UUID(), sa.ForeignKey("alert_events.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("queued_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_alert_emails_user_id", "alert_emails", ["user_id"])
    op.create_index(
        "ix_alert_emails_waiting", "alert_emails", ["event_id"], postgresql_where=sa.text("queued_at IS NULL")
    )


def downgrade() -> None:
    op.drop_table("alert_emails")
    op.drop_index("ix_alert_events_without_recipients", table_name="alert_events")
    op.drop_column("alert_events", "recipients_assigned_at")
