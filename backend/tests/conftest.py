import asyncio
import os
from pathlib import Path

os.environ.setdefault("DURISENSE_ENVIRONMENT", "test")
os.environ.setdefault("DURISENSE_DATABASE_URL", "sqlite+aiosqlite:////tmp/test.db")
os.environ.setdefault("DURISENSE_SECRET_KEY", "test-secret-key-at-least-32-characters")
os.environ.setdefault("DURISENSE_COOKIE_SECURE", "false")
os.environ.setdefault("DURISENSE_EXPOSE_DEV_TOKENS", "true")

from alembic import command
from alembic.config import Config
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import Base
from app.db.session import engine
from app.main import app

migrated = False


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
        async with engine.begin() as connection:
            # The background jobs would lock tables in the middle of a test.
            await connection.execute(text("SELECT alter_job(job_id, scheduled => false) FROM timescaledb_information.jobs"))
        migrated = True
    async with engine.begin() as connection:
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
