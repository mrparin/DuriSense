"""Identity and tenant isolation baseline."""

from alembic import op

revision = "20260816_01"
down_revision = None
branch_labels = None
depends_on = None

# Written out in full: the models keep changing, and later revisions build on the tables as they were here.
TABLES = {
    "email_outbox": (
        """
        CREATE TABLE email_outbox (
            recipient VARCHAR(320) NOT NULL,
            template VARCHAR(64) NOT NULL,
            payload JSON NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            sent_at TIMESTAMP WITH TIME ZONE,
            id UUID NOT NULL,
            CONSTRAINT pk_email_outbox PRIMARY KEY (id)
        )
        """,
        "CREATE INDEX ix_email_outbox_recipient ON email_outbox (recipient)",
    ),
    "request_throttles": (
        """
        CREATE TABLE request_throttles (
            action VARCHAR(32) NOT NULL,
            key_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            id UUID NOT NULL,
            CONSTRAINT pk_request_throttles PRIMARY KEY (id)
        )
        """,
        "CREATE INDEX ix_request_throttles_created_at ON request_throttles (created_at)",
        "CREATE INDEX ix_request_throttles_lookup ON request_throttles (action, key_hash, created_at)",
    ),
    "roles": (
        """
        CREATE TABLE roles (
            code VARCHAR(6) NOT NULL,
            name VARCHAR(100) NOT NULL,
            id UUID NOT NULL,
            CONSTRAINT pk_roles PRIMARY KEY (id),
            CONSTRAINT uq_roles_code UNIQUE (code)
        )
        """,
    ),
    "tenants": (
        """
        CREATE TABLE tenants (
            name VARCHAR(200) NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_tenants PRIMARY KEY (id)
        )
        """,
    ),
    "users": (
        """
        CREATE TABLE users (
            email VARCHAR(320) NOT NULL,
            full_name VARCHAR(200) NOT NULL,
            phone VARCHAR(32),
            password_hash VARCHAR(512) NOT NULL,
            status VARCHAR(20) NOT NULL,
            email_verified_at TIMESTAMP WITH TIME ZONE,
            admin_approved_at TIMESTAMP WITH TIME ZONE,
            admin_approved_by UUID,
            activation_method VARCHAR(14),
            failed_login_count INTEGER NOT NULL,
            locked_until TIMESTAMP WITH TIME ZONE,
            mfa_secret VARCHAR(64),
            timezone VARCHAR(64) NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_users PRIMARY KEY (id),
            CONSTRAINT fk_users_admin_approved_by_users FOREIGN KEY(admin_approved_by) REFERENCES users (id) ON DELETE SET NULL
        )
        """,
        "CREATE UNIQUE INDEX ix_users_email ON users (email)",
        "CREATE INDEX ix_users_status ON users (status)",
    ),
    "account_status_history": (
        """
        CREATE TABLE account_status_history (
            user_id UUID NOT NULL,
            from_status VARCHAR(20),
            to_status VARCHAR(20) NOT NULL,
            actor_id UUID,
            reason TEXT,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            id UUID NOT NULL,
            CONSTRAINT pk_account_status_history PRIMARY KEY (id),
            CONSTRAINT fk_account_status_history_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
            CONSTRAINT fk_account_status_history_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL
        )
        """,
        "CREATE INDEX ix_account_status_history_user_id ON account_status_history (user_id)",
    ),
    "audit_logs": (
        """
        CREATE TABLE audit_logs (
            actor_id UUID,
            tenant_id UUID,
            action VARCHAR(100) NOT NULL,
            resource_type VARCHAR(100) NOT NULL,
            resource_id VARCHAR(64),
            detail JSON,
            request_id VARCHAR(64) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            id UUID NOT NULL,
            CONSTRAINT pk_audit_logs PRIMARY KEY (id),
            CONSTRAINT fk_audit_logs_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL,
            CONSTRAINT fk_audit_logs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE SET NULL
        )
        """,
        "CREATE INDEX ix_audit_logs_action ON audit_logs (action)",
        "CREATE INDEX ix_audit_logs_actor_id ON audit_logs (actor_id)",
        "CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at)",
        "CREATE INDEX ix_audit_logs_request_id ON audit_logs (request_id)",
        "CREATE INDEX ix_audit_logs_tenant_id ON audit_logs (tenant_id)",
    ),
    "login_history": (
        """
        CREATE TABLE login_history (
            user_id UUID,
            email_hash VARCHAR(64) NOT NULL,
            attempted_at TIMESTAMP WITH TIME ZONE NOT NULL,
            success BOOLEAN NOT NULL,
            reason VARCHAR(64) NOT NULL,
            ip_hash VARCHAR(64),
            id UUID NOT NULL,
            CONSTRAINT pk_login_history PRIMARY KEY (id),
            CONSTRAINT fk_login_history_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
        )
        """,
        "CREATE INDEX ix_login_history_attempted_at ON login_history (attempted_at)",
        "CREATE INDEX ix_login_history_email_hash ON login_history (email_hash)",
        "CREATE INDEX ix_login_history_user_id ON login_history (user_id)",
    ),
    "memberships": (
        """
        CREATE TABLE memberships (
            tenant_id UUID NOT NULL,
            user_id UUID NOT NULL,
            role VARCHAR(6) NOT NULL,
            active BOOLEAN NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_memberships PRIMARY KEY (id),
            CONSTRAINT uq_memberships_tenant_id UNIQUE (tenant_id, user_id),
            CONSTRAINT fk_memberships_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
            CONSTRAINT fk_memberships_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX ix_memberships_tenant_id ON memberships (tenant_id)",
        "CREATE INDEX ix_memberships_user_id ON memberships (user_id)",
    ),
    "one_time_tokens": (
        """
        CREATE TABLE one_time_tokens (
            user_id UUID NOT NULL,
            purpose VARCHAR(32) NOT NULL,
            token_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            used_at TIMESTAMP WITH TIME ZONE,
            id UUID NOT NULL,
            CONSTRAINT pk_one_time_tokens PRIMARY KEY (id),
            CONSTRAINT fk_one_time_tokens_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
            CONSTRAINT uq_one_time_tokens_token_hash UNIQUE (token_hash)
        )
        """,
        "CREATE INDEX ix_one_time_tokens_expires_at ON one_time_tokens (expires_at)",
        "CREATE INDEX ix_one_time_tokens_lookup ON one_time_tokens (purpose, token_hash)",
        "CREATE INDEX ix_one_time_tokens_user_id ON one_time_tokens (user_id)",
    ),
    "sessions": (
        """
        CREATE TABLE sessions (
            token_hash VARCHAR(64) NOT NULL,
            csrf_hash VARCHAR(64) NOT NULL,
            user_id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            revoked_at TIMESTAMP WITH TIME ZONE,
            ip_hash VARCHAR(64),
            user_agent VARCHAR(512),
            id UUID NOT NULL,
            CONSTRAINT pk_sessions PRIMARY KEY (id),
            CONSTRAINT fk_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX ix_sessions_expires_at ON sessions (expires_at)",
        "CREATE UNIQUE INDEX ix_sessions_token_hash ON sessions (token_hash)",
        "CREATE INDEX ix_sessions_user_id ON sessions (user_id)",
    ),
    "user_roles": (
        """
        CREATE TABLE user_roles (
            user_id UUID NOT NULL,
            role_id UUID NOT NULL,
            CONSTRAINT pk_user_roles PRIMARY KEY (user_id, role_id),
            CONSTRAINT fk_user_roles_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
            CONSTRAINT fk_user_roles_role_id_roles FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE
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
