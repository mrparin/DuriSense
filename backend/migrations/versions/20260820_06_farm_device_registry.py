"""Add the Phase 1C farm and device registry."""

from alembic import op

revision = "20260820_06"
down_revision = "20260816_05"
branch_labels = None
depends_on = None

# Written out in full: the models keep changing, and later revisions build on the tables as they were here.
TABLES = {
    "farms": (
        """
        CREATE TABLE farms (
            tenant_id UUID NOT NULL,
            name VARCHAR(200) NOT NULL,
            timezone VARCHAR(64) NOT NULL,
            province VARCHAR(100),
            district VARCHAR(100),
            subdistrict VARCHAR(100),
            status VARCHAR(8) NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_farms PRIMARY KEY (id),
            CONSTRAINT uq_farms_tenant_id UNIQUE (tenant_id, name),
            CONSTRAINT fk_farms_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX ix_farms_status ON farms (status)",
        "CREATE INDEX ix_farms_tenant_id ON farms (tenant_id)",
    ),
    "farm_memberships": (
        """
        CREATE TABLE farm_memberships (
            tenant_id UUID NOT NULL,
            farm_id UUID NOT NULL,
            user_id UUID NOT NULL,
            role VARCHAR(10) NOT NULL,
            active BOOLEAN NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_farm_memberships PRIMARY KEY (id),
            CONSTRAINT uq_farm_memberships_farm_id UNIQUE (farm_id, user_id),
            CONSTRAINT fk_farm_memberships_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
            CONSTRAINT fk_farm_memberships_farm_id_farms FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE CASCADE,
            CONSTRAINT fk_farm_memberships_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX ix_farm_memberships_farm_id ON farm_memberships (farm_id)",
        "CREATE INDEX ix_farm_memberships_tenant_id ON farm_memberships (tenant_id)",
        "CREATE INDEX ix_farm_memberships_user_id ON farm_memberships (user_id)",
    ),
    "plots": (
        """
        CREATE TABLE plots (
            tenant_id UUID NOT NULL,
            farm_id UUID NOT NULL,
            name VARCHAR(200) NOT NULL,
            area_rai FLOAT,
            crop_variety VARCHAR(120),
            notes TEXT,
            active BOOLEAN NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_plots PRIMARY KEY (id),
            CONSTRAINT uq_plots_farm_id UNIQUE (farm_id, name),
            CONSTRAINT ck_plots_area_rai_nonnegative CHECK (area_rai IS NULL OR area_rai >= 0),
            CONSTRAINT fk_plots_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
            CONSTRAINT fk_plots_farm_id_farms FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX ix_plots_active ON plots (active)",
        "CREATE INDEX ix_plots_farm_id ON plots (farm_id)",
        "CREATE INDEX ix_plots_tenant_id ON plots (tenant_id)",
    ),
    "devices": (
        """
        CREATE TABLE devices (
            tenant_id UUID NOT NULL,
            farm_id UUID NOT NULL,
            plot_id UUID,
            device_code VARCHAR(100) NOT NULL,
            display_name VARCHAR(200) NOT NULL,
            kind VARCHAR(15) NOT NULL,
            status VARCHAR(14) NOT NULL,
            firmware_version VARCHAR(100),
            last_seen_at TIMESTAMP WITH TIME ZONE,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_devices PRIMARY KEY (id),
            CONSTRAINT uq_devices_tenant_id UNIQUE (tenant_id, device_code),
            CONSTRAINT fk_devices_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
            CONSTRAINT fk_devices_farm_id_farms FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE CASCADE,
            CONSTRAINT fk_devices_plot_id_plots FOREIGN KEY(plot_id) REFERENCES plots (id) ON DELETE SET NULL
        )
        """,
        "CREATE INDEX ix_devices_farm_id ON devices (farm_id)",
        "CREATE INDEX ix_devices_kind ON devices (kind)",
        "CREATE INDEX ix_devices_plot_id ON devices (plot_id)",
        "CREATE INDEX ix_devices_status ON devices (status)",
        "CREATE INDEX ix_devices_tenant_id ON devices (tenant_id)",
    ),
    "weather_stations": (
        """
        CREATE TABLE weather_stations (
            device_id UUID NOT NULL,
            model VARCHAR(120),
            serial_number VARCHAR(120),
            CONSTRAINT pk_weather_stations PRIMARY KEY (device_id),
            CONSTRAINT fk_weather_stations_device_id_devices FOREIGN KEY(device_id) REFERENCES devices (id) ON DELETE CASCADE
        )
        """,
    ),
    "soil_sensors": (
        """
        CREATE TABLE soil_sensors (
            device_id UUID NOT NULL,
            sensor_type VARCHAR(11) NOT NULL,
            modbus_address INTEGER,
            CONSTRAINT pk_soil_sensors PRIMARY KEY (device_id),
            CONSTRAINT ck_soil_sensors_modbus_address_range CHECK (modbus_address IS NULL OR (modbus_address >= 1 AND modbus_address <= 247)),
            CONSTRAINT fk_soil_sensors_device_id_devices FOREIGN KEY(device_id) REFERENCES devices (id) ON DELETE CASCADE
        )
        """,
    ),
    "sensor_assignments": (
        """
        CREATE TABLE sensor_assignments (
            tenant_id UUID NOT NULL,
            farm_id UUID NOT NULL,
            plot_id UUID NOT NULL,
            sensor_id UUID NOT NULL,
            station_id UUID NOT NULL,
            valid_from TIMESTAMP WITH TIME ZONE NOT NULL,
            valid_to TIMESTAMP WITH TIME ZONE,
            installation_depth_cm FLOAT,
            installed_by UUID NOT NULL,
            note TEXT,
            id UUID NOT NULL,
            CONSTRAINT pk_sensor_assignments PRIMARY KEY (id),
            CONSTRAINT ck_sensor_assignments_valid_time_order CHECK (valid_to IS NULL OR valid_to > valid_from),
            CONSTRAINT fk_sensor_assignments_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
            CONSTRAINT fk_sensor_assignments_farm_id_farms FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE CASCADE,
            CONSTRAINT fk_sensor_assignments_plot_id_plots FOREIGN KEY(plot_id) REFERENCES plots (id) ON DELETE RESTRICT,
            CONSTRAINT fk_sensor_assignments_sensor_id_soil_sensors FOREIGN KEY(sensor_id) REFERENCES soil_sensors (device_id) ON DELETE RESTRICT,
            CONSTRAINT fk_sensor_assignments_station_id_weather_stations FOREIGN KEY(station_id) REFERENCES weather_stations (device_id) ON DELETE RESTRICT,
            CONSTRAINT fk_sensor_assignments_installed_by_users FOREIGN KEY(installed_by) REFERENCES users (id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX ix_sensor_assignments_farm_id ON sensor_assignments (farm_id)",
        "CREATE INDEX ix_sensor_assignments_lookup ON sensor_assignments (sensor_id, valid_from, valid_to)",
        "CREATE INDEX ix_sensor_assignments_plot_id ON sensor_assignments (plot_id)",
        "CREATE INDEX ix_sensor_assignments_sensor_id ON sensor_assignments (sensor_id)",
        "CREATE INDEX ix_sensor_assignments_station_id ON sensor_assignments (station_id)",
        "CREATE INDEX ix_sensor_assignments_tenant_id ON sensor_assignments (tenant_id)",
        "CREATE INDEX ix_sensor_assignments_valid_from ON sensor_assignments (valid_from)",
        "CREATE INDEX ix_sensor_assignments_valid_to ON sensor_assignments (valid_to)",
    ),
    "device_credentials": (
        """
        CREATE TABLE device_credentials (
            device_id UUID NOT NULL,
            secret_hash VARCHAR(64) NOT NULL,
            issued_by UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            revoked_at TIMESTAMP WITH TIME ZONE,
            id UUID NOT NULL,
            CONSTRAINT pk_device_credentials PRIMARY KEY (id),
            CONSTRAINT fk_device_credentials_device_id_devices FOREIGN KEY(device_id) REFERENCES devices (id) ON DELETE CASCADE,
            CONSTRAINT uq_device_credentials_secret_hash UNIQUE (secret_hash),
            CONSTRAINT fk_device_credentials_issued_by_users FOREIGN KEY(issued_by) REFERENCES users (id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX ix_device_credentials_device_id ON device_credentials (device_id)",
        "CREATE INDEX ix_device_credentials_revoked_at ON device_credentials (revoked_at)",
    ),
    "decommission_records": (
        """
        CREATE TABLE decommission_records (
            device_id UUID NOT NULL,
            actor_id UUID NOT NULL,
            reason VARCHAR(500) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            id UUID NOT NULL,
            CONSTRAINT pk_decommission_records PRIMARY KEY (id),
            CONSTRAINT fk_decommission_records_device_id_devices FOREIGN KEY(device_id) REFERENCES devices (id) ON DELETE RESTRICT,
            CONSTRAINT fk_decommission_records_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX ix_decommission_records_created_at ON decommission_records (created_at)",
        "CREATE INDEX ix_decommission_records_device_id ON decommission_records (device_id)",
    ),
}


def upgrade() -> None:
    for statements in TABLES.values():
        for statement in statements:
            op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
