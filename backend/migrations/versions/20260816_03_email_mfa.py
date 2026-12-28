"""Add email delivery state and administrator MFA lifecycle."""

import sqlalchemy as sa
from alembic import op

revision = "20260816_03"
down_revision = "20260816_02"
branch_labels = None
depends_on = None

# Written out in full: the models keep changing, and later revisions build on the tables as they were here.
TABLES = {
    "mfa_enrollments": (
        """
        CREATE TABLE mfa_enrollments (
            user_id UUID NOT NULL,
            token_hash VARCHAR(64) NOT NULL,
            secret_encrypted VARCHAR(512) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            used_at TIMESTAMP WITH TIME ZONE,
            id UUID NOT NULL,
            CONSTRAINT pk_mfa_enrollments PRIMARY KEY (id),
            CONSTRAINT fk_mfa_enrollments_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX ix_mfa_enrollments_expires_at ON mfa_enrollments (expires_at)",
        "CREATE UNIQUE INDEX ix_mfa_enrollments_token_hash ON mfa_enrollments (token_hash)",
        "CREATE INDEX ix_mfa_enrollments_user_id ON mfa_enrollments (user_id)",
    ),
    "mfa_recovery_codes": (
        """
        CREATE TABLE mfa_recovery_codes (
            user_id UUID NOT NULL,
            code_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            used_at TIMESTAMP WITH TIME ZONE,
            id UUID NOT NULL,
            CONSTRAINT pk_mfa_recovery_codes PRIMARY KEY (id),
            CONSTRAINT fk_mfa_recovery_codes_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
        """,
        "CREATE UNIQUE INDEX ix_mfa_recovery_codes_code_hash ON mfa_recovery_codes (code_hash)",
        "CREATE INDEX ix_mfa_recovery_codes_user_id ON mfa_recovery_codes (user_id)",
    ),
}


def upgrade() -> None:
    op.add_column("email_outbox", sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("email_outbox", sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("email_outbox", sa.Column("last_error", sa.String(length=500), nullable=True))
    op.create_index("ix_email_outbox_next_attempt_at", "email_outbox", ["next_attempt_at"])
    for statements in TABLES.values():
        for statement in statements:
            op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
    op.drop_index("ix_email_outbox_next_attempt_at", table_name="email_outbox")
    op.drop_column("email_outbox", "last_error")
    op.drop_column("email_outbox", "next_attempt_at")
    op.drop_column("email_outbox", "attempt_count")
