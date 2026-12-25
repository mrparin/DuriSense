"""research datasets: consent, requests, downloads and the researcher role

Revision ID: 20261225_16
Revises: 20261225_15
Create Date: 2026-12-25 23:40:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20261225_16"
down_revision = "20261225_15"
branch_labels = None
depends_on = None

# (table, column, old length, new length): "RESEARCHER" and "RESEARCH_REQUEST" do not fit in the old columns.
WIDENED = (("roles", "code", 6, 10), ("memberships", "role", 6, 10), ("permissions", "code", 12, 16))


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    moment = sa.DateTime(timezone=True)
    for table, column, old, new in WIDENED:
        op.alter_column(table, column, existing_type=sa.String(old), type_=sa.String(new), existing_nullable=False)

    op.create_table(
        "research_consents",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("tenant_id", uuid, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("farm_id", uuid, sa.ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("granted_by_id", uuid, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True),
        sa.Column("granted_at", moment, nullable=False),
        sa.Column("terms_version", sa.String(32), nullable=False),
        sa.Column("data_from", sa.Date(), nullable=False),
        sa.Column("include_province", sa.Boolean(), nullable=False),
        sa.Column("revoked_at", moment, nullable=True, index=True),
        sa.Column("revoked_by_id", uuid, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index(
        "uq_research_consents_active_farm", "research_consents", ["farm_id"], unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "research_datasets",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("requested_by_id", uuid, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("metric_keys", sa.JSON(), nullable=False),
        sa.Column("interval_bucket", sa.String(8), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("terms_version", sa.String(32), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, index=True),
        sa.Column("decided_by_id", uuid, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", moment, nullable=True),
        sa.Column("decision_note", sa.String(500), nullable=True),
        sa.Column("access_until", moment, nullable=True),
        sa.Column("pseudonym_key", sa.String(64), nullable=False),
        sa.Column("created_at", moment, nullable=False),
        sa.Column("updated_at", moment, nullable=False),
    )
    op.create_table(
        "research_downloads",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("dataset_id", uuid, sa.ForeignKey("research_datasets.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("downloaded_by_id", uuid, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True),
        sa.Column("created_at", moment, nullable=False, index=True),
        sa.Column("file_format", sa.String(8), nullable=False),
        sa.Column("schema_version", sa.String(16), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
    )
    op.create_table(
        "research_download_farms",
        sa.Column("download_id", uuid, sa.ForeignKey("research_downloads.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("farm_id", uuid, sa.ForeignKey("farms.id", ondelete="CASCADE"), primary_key=True, index=True),
    )


def downgrade() -> None:
    op.drop_table("research_download_farms")
    op.drop_table("research_downloads")
    op.drop_table("research_datasets")
    op.drop_table("research_consents")
    # The previous version does not know the researcher role; its links go with it.
    op.execute("DELETE FROM roles WHERE code = 'RESEARCHER'")
    op.execute("DELETE FROM permissions WHERE code = 'RESEARCH_REQUEST'")
    for table, column, old, new in WIDENED:
        op.alter_column(table, column, existing_type=sa.String(new), type_=sa.String(old), existing_nullable=False)
