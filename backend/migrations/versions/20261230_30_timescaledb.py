"""sensor data in TimescaleDB hypertables, old parts compressed

Revision ID: 20261230_30
Revises: 20261230_29
Create Date: 2026-12-30 10:00:00.000000

The tables are converted in place, about a minute for two million readings. Nothing can be stored meanwhile.
Needs the image timescale/timescaledb; see docs/phase-1/12-timescaledb-trial.md.
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "20261230_30"
down_revision = "20261230_29"
branch_labels = None
depends_on = None

DAYS = 86400
READING = "tenant_id, farm_id, station_id, sensor_id, plot_id, metric_key"
# Table: time column, length of a part, age at which a part is compressed, what the compressed rows are grouped by.
HYPERTABLES = {
    "sensor_readings": ("observed_at", "INTERVAL '28 days'", "INTERVAL '14 days'", READING),
    "device_health_history": ("recorded_at", "INTERVAL '28 days'", "INTERVAL '14 days'", "tenant_id, station_id"),
    "raw_mqtt_messages": ("received_at", "INTERVAL '28 days'", "INTERVAL '14 days'", "tenant_id, station_id"),
    # The time of a summary is a number of seconds.
    "reading_summaries": ("bucket", f"BIGINT '{28 * DAYS}'", f"BIGINT '{14 * DAYS}'", READING),
}


def take_off_keys(table: str, primary_key: str) -> list[str]:
    """Drop all keys and indexes, and return the statements that make them again.

    Moving the rows with the indexes in place takes many times longer than making the indexes afterwards.
    """
    bind = op.get_bind()
    again = [f"ALTER TABLE {table} ADD CONSTRAINT pk_{table} PRIMARY KEY ({primary_key})"]
    for name, kind, definition in bind.execute(sa.text(
        "SELECT conname, contype::text, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = to_regclass(:table) AND contype IN ('p', 'f')"
    ), {"table": table}).all():
        op.execute(f'ALTER TABLE {table} DROP CONSTRAINT "{name}"')
        if kind == "f":
            again.append(f'ALTER TABLE {table} ADD CONSTRAINT "{name}" {definition}')
    for name, definition in bind.execute(sa.text(
        "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = current_schema() AND tablename = :table"
    ), {"table": table}).all():
        op.execute(f'DROP INDEX "{name}"')
        again.append(definition)
    return again


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
    op.execute(
        "CREATE FUNCTION unix_now() RETURNS BIGINT LANGUAGE SQL STABLE "
        "AS $$ SELECT extract(epoch FROM now())::BIGINT $$"
    )
    for table, (column, length, age, groups) in HYPERTABLES.items():
        statements = take_off_keys(table, f"id, {column}")
        op.execute(
            f"SELECT create_hypertable('{table}', by_range('{column}', {length}), "
            "create_default_indexes => false, migrate_data => true)"
        )
        for statement in statements:
            op.execute(statement)
        op.execute(
            f"ALTER TABLE {table} SET (timescaledb.enable_columnstore, "
            f"timescaledb.segmentby = '{groups}', timescaledb.orderby = '{column} DESC')"
        )
        if table == "reading_summaries":
            op.execute(f"SELECT set_integer_now_func('{table}', 'unix_now')")
        # Runs in the background from now on. The first round compresses everything that is old already.
        op.execute(f"CALL add_columnstore_policy('{table}', after => {age})")
        op.execute(f"ANALYZE {table}")


def downgrade() -> None:
    for table in reversed(HYPERTABLES):
        op.execute(f"CALL remove_columnstore_policy('{table}')")
        statements = take_off_keys(table, "id")
        op.execute(f"CREATE TABLE {table}_plain (LIKE {table} INCLUDING DEFAULTS)")
        op.execute(f"INSERT INTO {table}_plain SELECT * FROM {table}")
        op.execute(f"DROP TABLE {table}")
        op.execute(f"ALTER TABLE {table}_plain RENAME TO {table}")
        for statement in statements:
            op.execute(statement)
        op.execute(f"ANALYZE {table}")
    op.execute("DROP FUNCTION unix_now()")
    op.execute("DROP EXTENSION timescaledb")
