"""warning of days without rain, and what became of the questions to TMD

Revision ID: 20270102_37
Revises: 20270102_36
Create Date: 2027-01-02 17:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20270102_37"
down_revision = "20270102_36"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("farms", sa.Column("warn_dry_spell", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.create_table(
        "tmd_status",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("failing_since", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("alerted_state", sa.String(length=16)),
        sa.Column("alerted_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tmd_status")),
    )


def downgrade() -> None:
    op.drop_table("tmd_status")
    op.drop_column("farms", "warn_dry_spell")
