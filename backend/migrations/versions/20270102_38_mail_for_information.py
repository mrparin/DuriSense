"""people choose whether matters for information come by mail

Revision ID: 20270102_38
Revises: 20270102_37
Create Date: 2027-01-02 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20270102_38"
down_revision = "20270102_37"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notification_preferences", sa.Column("email_info", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column("notification_preferences", "email_info")
