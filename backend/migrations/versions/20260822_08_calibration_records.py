"""Add calibration_records table for soil sensor calibration metadata."""

from alembic import op

revision = "20260822_08"
down_revision = "20260820_07"
branch_labels = None
depends_on = None

# Written out in full: the models keep changing, and later revisions build on the tables as they were here.
TABLES = {
    "calibration_records": (
        """
        CREATE TABLE calibration_records (
            tenant_id UUID NOT NULL,
            farm_id UUID NOT NULL,
            sensor_id UUID NOT NULL,
            operator_id UUID NOT NULL,
            calibrated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            formula_type VARCHAR(50),
            offset_value FLOAT,
            scale_factor FLOAT,
            temperature_compensation BOOLEAN NOT NULL,
            notes TEXT,
            id UUID NOT NULL,
            CONSTRAINT pk_calibration_records PRIMARY KEY (id),
            CONSTRAINT fk_calibration_records_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
            CONSTRAINT fk_calibration_records_farm_id_farms FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE CASCADE,
            CONSTRAINT fk_calibration_records_sensor_id_soil_sensors FOREIGN KEY(sensor_id) REFERENCES soil_sensors (device_id) ON DELETE RESTRICT,
            CONSTRAINT fk_calibration_records_operator_id_users FOREIGN KEY(operator_id) REFERENCES users (id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX ix_calibration_records_calibrated_at ON calibration_records (calibrated_at)",
        "CREATE INDEX ix_calibration_records_farm_id ON calibration_records (farm_id)",
        "CREATE INDEX ix_calibration_records_operator_id ON calibration_records (operator_id)",
        "CREATE INDEX ix_calibration_records_sensor_id ON calibration_records (sensor_id)",
        "CREATE INDEX ix_calibration_records_tenant_id ON calibration_records (tenant_id)",
    ),
}


def upgrade() -> None:
    for statements in TABLES.values():
        for statement in statements:
            op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
