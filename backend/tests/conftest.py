import asyncio
import os
from pathlib import Path

os.environ.setdefault("DURISENSE_ENVIRONMENT", "test")
os.environ.setdefault("DURISENSE_DATABASE_URL", "sqlite+aiosqlite:////tmp/test.db")
os.environ.setdefault("DURISENSE_SECRET_KEY", "test-secret-key-at-least-32-characters")
os.environ.setdefault("DURISENSE_COOKIE_SECURE", "false")
os.environ.setdefault("DURISENSE_EXPOSE_DEV_TOKENS", "true")
os.environ.setdefault("DURISENSE_SOCIAL_SIMULATED", "true")

from alembic import command
from alembic.config import Config
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.db.accounts import RIGHTS, set_up_account
from app.db.base import Base
from app.db.session import engine
from app.main import app

migrated = False


def account(service: str) -> str:
    # Accounts belong to all databases of a server together, and other test runs may use that server too.
    return f"{service}_{engine.url.database}"


def use_rights_of(service: str, engine: AsyncEngine) -> None:
    """On PostgreSQL, a service may do in the tests only what its own database account allows in a real installation."""
    if engine.dialect.name == "postgresql":
        @event.listens_for(engine.sync_engine, "begin")
        def take_role(connection):
            connection.exec_driver_sql(f"SET LOCAL ROLE {account(service)}")


def sessions_of(service: str) -> async_sessionmaker:
    own_engine = create_async_engine(engine.url)
    use_rights_of(service, own_engine)
    return async_sessionmaker(own_engine)


# Has all rights, for making and emptying the tables.
owner_engine = create_async_engine(engine.url)
use_rights_of("api", engine)


@pytest_asyncio.fixture(autouse=True)
async def clean_database():
    if engine.dialect.name == "postgresql":
        await empty_real_database()
    else:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)
    yield


async def empty_real_database():
    """On PostgreSQL the tables come from the migrations, so that the tests see the same ones as a real installation."""
    global migrated
    if not migrated:
        # In a thread: the migrations start an event loop of their own.
        await asyncio.to_thread(command.upgrade, Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
        async with owner_engine.begin() as connection:
            # The background jobs would lock tables in the middle of a test.
            for service in RIGHTS:
                await set_up_account(connection, service, account(service), password="only-used-in-this-test-database")
            await connection.execute(text("SELECT alter_job(job_id, scheduled => false) FROM timescaledb_information.jobs"))
        migrated = True
    async with owner_engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {', '.join(Base.metadata.tables)} CASCADE"))


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as value:
        yield value


@pytest_asyncio.fixture(autouse=True)
async def sent_relay_messages(monkeypatch):
    """Record relay commands instead of publishing them, so tests never reach a real broker."""
    sent: list[tuple[str, dict]] = []

    async def record(topic: str, payload: dict) -> None:
        sent.append((topic, payload))

    monkeypatch.setattr("app.domains.operations.relay_dispatch.publish_relay_message", record)
    return sent
