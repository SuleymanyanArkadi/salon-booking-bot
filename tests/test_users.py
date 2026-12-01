"""Needs a migrated PostgreSQL; set TEST_DATABASE_URL to run."""

import os

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import User
from app.db.users import upsert_user

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


async def test_upsert_creates_then_updates_one_row():
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    async with sessions.begin() as session:
        await session.execute(delete(User))
        await upsert_user(session, 5_000_000_000, "Ann", "ann")
        await upsert_user(session, 5_000_000_000, "Ann Lee", None)

    async with sessions() as session:
        users = (await session.scalars(select(User))).all()
    await engine.dispose()

    assert [(u.telegram_id, u.full_name, u.username) for u in users] == [
        (5_000_000_000, "Ann Lee", None)
    ]
