"""station passwords are stored in the form the MQTT broker checks

Revision ID: 20261229_20
Revises: 20261228_19
Create Date: 2026-12-29 09:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261229_20"
down_revision = "20261228_19"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("device_credentials", "secret_hash", existing_type=sa.String(64), type_=sa.String(255))
    op.alter_column("device_credentials", "issued_by", existing_type=sa.UUID(), nullable=True)
    # The broker cannot check the old hashes, so these passwords have to be issued again.
    op.execute("UPDATE device_credentials SET revoked_at = now() WHERE revoked_at IS NULL")


def downgrade() -> None:
    op.execute("DELETE FROM device_credentials WHERE issued_by IS NULL")
    op.execute(
        "UPDATE device_credentials SET secret_hash = left(secret_hash, 64), revoked_at = coalesce(revoked_at, now())"
    )
    op.alter_column("device_credentials", "issued_by", existing_type=sa.UUID(), nullable=False)
    op.alter_column("device_credentials", "secret_hash", existing_type=sa.String(255), type_=sa.String(64))
