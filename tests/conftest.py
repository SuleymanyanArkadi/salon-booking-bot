import os

import pytest
from chatter import DISPATCHER, Chatter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.seed import seed


@pytest.fixture
async def sessions():
    """A session factory on an emptied, already migrated PostgreSQL."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    engine = create_async_engine(url)
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def chat(sessions):
    """A fake Telegram chat with the demo salon behind it."""
    async with sessions.begin() as session:
        await seed(session)
    DISPATCHER["sessions"] = sessions
    return Chatter()
