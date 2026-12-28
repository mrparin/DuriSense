"""Add permission-backed RBAC tables."""

from alembic import op

revision = "20260816_02"
down_revision = "20260816_01"
branch_labels = None
depends_on = None

# Written out in full: the models keep changing, and later revisions build on the tables as they were here.
TABLES = {
    "permissions": (
        """
        CREATE TABLE permissions (
            code VARCHAR(12) NOT NULL,
            name VARCHAR(100) NOT NULL,
            id UUID NOT NULL,
            CONSTRAINT pk_permissions PRIMARY KEY (id),
            CONSTRAINT uq_permissions_code UNIQUE (code)
        )
        """,
    ),
    "role_permissions": (
        """
        CREATE TABLE role_permissions (
            role_id UUID NOT NULL,
            permission_id UUID NOT NULL,
            CONSTRAINT pk_role_permissions PRIMARY KEY (role_id, permission_id),
            CONSTRAINT fk_role_permissions_role_id_roles FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE,
            CONSTRAINT fk_role_permissions_permission_id_permissions FOREIGN KEY(permission_id) REFERENCES permissions (id) ON DELETE CASCADE
        )
        """,
    ),
}


def upgrade() -> None:
    for statements in TABLES.values():
        for statement in statements:
            op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
