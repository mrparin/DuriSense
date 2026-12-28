"""notification preferences belong to a person, who need not be in an organisation

Revision ID: 20261228_19
Revises: 20261228_18
Create Date: 2026-12-28 23:40:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261228_19"
down_revision = "20261228_18"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("notification_preferences", "tenant_id", existing_type=sa.UUID(), nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM notification_preferences WHERE tenant_id IS NULL")
    op.alter_column("notification_preferences", "tenant_id", existing_type=sa.UUID(), nullable=False)
