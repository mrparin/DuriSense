"""Gives every service its own database account, with only the rights that it needs.

Runs after the migrations, as the owner of the tables (`python -m app.db.accounts`). The logins come from the
environment as `name:password`; a service without one keeps using the owner's account. Rights that are no longer
listed here are taken away. The whole test suite uses these rights on TimescaleDB, so a missing one shows up there.
"""
import asyncio
import os
import re

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.core.config import get_settings

READ, ADD, CHANGE, REMOVE = "SELECT", "INSERT", "UPDATE", "DELETE"
ALL_TABLES = "*"

# Service -> table, or table (columns) -> rights.
RIGHTS: dict[str, dict[str, tuple[str, ...]]] = {
    # The web site. It cannot change the tables themselves, and nobody can rewrite the audit log through it.
    "api": {
        ALL_TABLES: (READ, ADD, CHANGE, REMOVE),
        "audit_logs": (READ, ADD),
        # What the backup found is not for it to change, only when it sent a mail about that.
        "backup_status": (READ, ADD),
        "backup_status (alerted_at)": (CHANGE,),
    },
    # Stores what stations report, and runs the alerts, schedules and watering. It sees no people and no passwords.
    "ingestor": {
        **dict.fromkeys(("farms", "plots", "weather_stations", "soil_sensors", "alert_rules"), (READ,)),
        **dict.fromkeys(("sensor_assignments", "calibration_records"), (READ,)),
        **dict.fromkeys(("forecast_places", "hourly_forecasts"), (READ,)),
        "device_credentials (device_id, issued_by, revoked_at)": (READ,),
        "devices": (READ, CHANGE),
        "raw_mqtt_messages": (READ, ADD),
        "sensor_readings": (READ, ADD),
        "device_health_history": (READ, ADD),
        **dict.fromkeys(("reading_summaries", "alert_events"), (READ, ADD, CHANGE)),
        **dict.fromkeys(("relay_channels", "relay_schedules", "auto_waterings"), (READ, CHANGE)),
        "relay_commands": (READ, ADD, CHANGE),
        "relay_command_events": (READ, ADD),
    },
    # Writes the broker's list of stations.
    "mqtt_access": {
        "devices (id, tenant_id, farm_id, device_code, status)": (READ,),
        "device_credentials (device_id, secret_hash, revoked_at)": (READ,),
    },
    # Makes up stations and gives them passwords.
    "simulator": {
        **dict.fromkeys(("farms", "plots", "relay_channels", "auto_waterings"), (READ,)),
        **dict.fromkeys(("sensor_readings", "reading_summaries"), (READ,)),
        "users (id)": (READ,),
        "devices": (READ, ADD, CHANGE),
        **dict.fromkeys(("weather_stations", "soil_sensors", "sensor_assignments", "calibration_records"), (READ, ADD)),
        "device_credentials": (READ, ADD, CHANGE),
    },
    # Reads everything, because a backup holds everything (see EXTRA_ROLES).
    "backup": {
        "backup_status": (READ, ADD, CHANGE),
    },
}
EXTRA_ROLES = {"backup": ("pg_read_all_data",)}

LOGIN = re.compile(r"(?P<name>[a-z][a-z0-9_]{0,62}):(?P<password>[A-Za-z0-9_-]{24,})")


def logins_from(environment: dict[str, str], owner: str) -> dict[str, tuple[str, str]]:
    """Service -> name and password. Never says what a password is."""
    logins = {}
    for service in RIGHTS:
        setting = f"DURISENSE_DB_{service.upper()}_LOGIN"
        if not (value := environment.get(setting)):
            continue
        if not (match := LOGIN.fullmatch(value)):
            raise SystemExit(f"{setting} must be name:password, the password at least 24 letters, digits, - or _")
        logins[service] = (match["name"], match["password"])
    names = [name for name, _ in logins.values()]
    if owner in names or len(set(names)) < len(names):
        raise SystemExit("Every service needs a name of its own, and not the one of the owner of the database")
    return logins


async def run_quoted(db: AsyncConnection, template: str, **values: str) -> None:
    """For statements that take no parameters. PostgreSQL itself puts the quotes: %I around names, %L around values."""
    names = re.findall(r"%[IL]\((\w+)\)", template)
    plain = re.sub(r"(%[IL])\(\w+\)", r"\1", template)
    marks = "".join(f", CAST(:{name} AS text)" for name in names)
    await db.exec_driver_sql(await db.scalar(text(f"SELECT format('{plain}'{marks})"), values))


async def grant_rights(db: AsyncConnection, service: str, name: str) -> None:
    """Makes the rights of an account exactly those in RIGHTS."""
    tables = (await db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))).all()
    await run_quoted(db, "GRANT USAGE ON SCHEMA public TO %I(name)", name=name)
    await run_quoted(db, "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I(name)", name=name)
    rights = dict(RIGHTS[service])
    everywhere = rights.pop(ALL_TABLES, ())
    if everywhere:
        rights = {table: everywhere for table in tables if table != "alembic_version"} | rights
    for target, allowed in rights.items():
        table, _, columns = target.partition(" ")
        what = ", ".join(f"{right} {columns}".strip() for right in allowed)
        await run_quoted(db, f"GRANT {what} ON public.%I(table) TO %I(name)", table=table, name=name)
    for role in EXTRA_ROLES.get(service, ()):
        await run_quoted(db, "GRANT %I(role) TO %I(name)", role=role, name=name)


async def set_up_account(db: AsyncConnection, service: str, name: str, password: str) -> None:
    if await db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname = :name"), {"name": name}):
        raise SystemExit(f"{name} has all rights in this database and cannot be the account of a service")
    if not await db.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": name}):
        await run_quoted(db, "CREATE ROLE %I(name)", name=name)
    await run_quoted(db, "ALTER ROLE %I(name) LOGIN PASSWORD %L(password)", name=name, password=password)
    await grant_rights(db, service, name)


async def main() -> None:
    url = get_settings().database_url
    logins = logins_from(dict(os.environ), owner=make_url(url).username or "")
    engine = create_async_engine(url)
    try:
        # All or nothing: services that are running never see an account without its rights.
        async with engine.begin() as db:
            for service, (name, password) in logins.items():
                await set_up_account(db, service, name, password)
    finally:
        await engine.dispose()
    print(f"Database accounts: {', '.join(logins) or 'none, every service uses the account of the owner'}")


if __name__ == "__main__":
    asyncio.run(main())
