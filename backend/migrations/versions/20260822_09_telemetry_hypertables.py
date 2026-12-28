"""Add telemetry tables: sensor_readings, device_health_history, raw_mqtt_messages."""

from alembic import op

revision = "20260822_09"
down_revision = "20260822_08"
branch_labels = None
depends_on = None

# Written out in full: the models keep changing, and later revisions build on the tables as they were here.
TABLES = {
    "sensor_readings": (
        """
        CREATE TABLE sensor_readings (
            tenant_id UUID NOT NULL,
            farm_id UUID NOT NULL,
            plot_id UUID,
            station_id UUID NOT NULL,
            sensor_id UUID,
            publisher_type VARCHAR(32) NOT NULL,
            sensor_type VARCHAR(32),
            metric_key VARCHAR(64) NOT NULL,
            raw_value DOUBLE PRECISION,
            normalized_value DOUBLE PRECISION,
            unit VARCHAR(32) NOT NULL,
            quality VARCHAR(32) NOT NULL,
            observed_at TIMESTAMP WITH TIME ZONE NOT NULL,
            received_at TIMESTAMP WITH TIME ZONE NOT NULL,
            message_id VARCHAR(64),
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_sensor_readings PRIMARY KEY (id),
            CONSTRAINT fk_sensor_readings_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
            CONSTRAINT fk_sensor_readings_farm_id_farms FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE CASCADE,
            CONSTRAINT fk_sensor_readings_plot_id_plots FOREIGN KEY(plot_id) REFERENCES plots (id) ON DELETE SET NULL,
            CONSTRAINT fk_sensor_readings_station_id_devices FOREIGN KEY(station_id) REFERENCES devices (id) ON DELETE CASCADE,
            CONSTRAINT fk_sensor_readings_sensor_id_devices FOREIGN KEY(sensor_id) REFERENCES devices (id) ON DELETE SET NULL
        )
        """,
        "CREATE INDEX ix_readings_plot_time ON sensor_readings (tenant_id, plot_id, observed_at)",
        "CREATE INDEX ix_readings_sensor_metric_time ON sensor_readings (tenant_id, farm_id, sensor_id, metric_key, observed_at)",
        "CREATE INDEX ix_readings_station_metric_time ON sensor_readings (tenant_id, farm_id, station_id, metric_key, observed_at)",
        "CREATE INDEX ix_sensor_readings_farm_id ON sensor_readings (farm_id)",
        "CREATE INDEX ix_sensor_readings_message_id ON sensor_readings (message_id)",
        "CREATE INDEX ix_sensor_readings_metric_key ON sensor_readings (metric_key)",
        "CREATE INDEX ix_sensor_readings_observed_at ON sensor_readings (observed_at)",
        "CREATE INDEX ix_sensor_readings_plot_id ON sensor_readings (plot_id)",
        "CREATE INDEX ix_sensor_readings_received_at ON sensor_readings (received_at)",
        "CREATE INDEX ix_sensor_readings_sensor_id ON sensor_readings (sensor_id)",
        "CREATE INDEX ix_sensor_readings_station_id ON sensor_readings (station_id)",
        "CREATE INDEX ix_sensor_readings_tenant_id ON sensor_readings (tenant_id)",
    ),
    "device_health_history": (
        """
        CREATE TABLE device_health_history (
            tenant_id UUID NOT NULL,
            station_id UUID NOT NULL,
            battery_pct DOUBLE PRECISION,
            battery_voltage DOUBLE PRECISION,
            rssi_dbm INTEGER,
            uptime_seconds INTEGER,
            firmware_version VARCHAR(64),
            status VARCHAR(32) NOT NULL,
            recorded_at TIMESTAMP WITH TIME ZONE NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_device_health_history PRIMARY KEY (id),
            CONSTRAINT fk_device_health_history_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE,
            CONSTRAINT fk_device_health_history_station_id_devices FOREIGN KEY(station_id) REFERENCES devices (id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX ix_device_health_history_recorded_at ON device_health_history (recorded_at)",
        "CREATE INDEX ix_device_health_history_station_id ON device_health_history (station_id)",
        "CREATE INDEX ix_device_health_history_tenant_id ON device_health_history (tenant_id)",
        "CREATE INDEX ix_health_station_time ON device_health_history (tenant_id, station_id, recorded_at)",
    ),
    "raw_mqtt_messages": (
        """
        CREATE TABLE raw_mqtt_messages (
            tenant_id UUID,
            station_id UUID,
            topic VARCHAR(256) NOT NULL,
            message_id VARCHAR(64),
            payload JSON NOT NULL,
            validation_status VARCHAR(32) NOT NULL,
            quarantine_reason TEXT,
            received_at TIMESTAMP WITH TIME ZONE NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_raw_mqtt_messages PRIMARY KEY (id),
            CONSTRAINT fk_raw_mqtt_messages_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE SET NULL,
            CONSTRAINT fk_raw_mqtt_messages_station_id_devices FOREIGN KEY(station_id) REFERENCES devices (id) ON DELETE SET NULL
        )
        """,
        "CREATE INDEX ix_raw_mqtt_messages_message_id ON raw_mqtt_messages (message_id)",
        "CREATE INDEX ix_raw_mqtt_messages_received_at ON raw_mqtt_messages (received_at)",
        "CREATE INDEX ix_raw_mqtt_messages_station_id ON raw_mqtt_messages (station_id)",
        "CREATE INDEX ix_raw_mqtt_messages_tenant_id ON raw_mqtt_messages (tenant_id)",
        "CREATE INDEX ix_raw_mqtt_messages_topic ON raw_mqtt_messages (topic)",
        "CREATE INDEX ix_raw_mqtt_messages_validation_status ON raw_mqtt_messages (validation_status)",
        "CREATE INDEX ix_raw_mqtt_status_time ON raw_mqtt_messages (validation_status, received_at)",
    ),
}


def upgrade() -> None:
    for statements in TABLES.values():
        for statement in statements:
            op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
