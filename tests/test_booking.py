import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import BusinessSettings
from app.db.models import Booking, Service, Staff, TimeOff
from app.db.users import upsert_user
from app.seed import seed
from app.services.booking import SlotUnavailable, available_slots, hold_slot

SETTINGS = BusinessSettings(business_timezone="Asia/Yerevan", slot_step_minutes=30, hold_minutes=15)
MONDAY = date(2027, 3, 1)
NOW = datetime(2027, 2, 1, tzinfo=UTC)
TEN = datetime(2027, 3, 1, 6, tzinfo=UTC)  # 10:00 in Yerevan
USER = 42


@pytest.fixture
async def salon(sessions):
    async with sessions.begin() as session:
        assert await seed(session)
        await upsert_user(session, USER, "Ann", None)
        anna = await session.scalar(select(Staff.id).where(Staff.name == "Anna"))
        haircut = await session.scalar(select(Service.id).where(Service.name == "Haircut"))
    return sessions, anna, haircut


async def hold(sessions, staff, service, starts_at=TEN, now=NOW):
    async with sessions.begin() as session:
        return await hold_slot(session, SETTINGS, USER, staff, service, starts_at, now)


async def slots(sessions, staff, service, day=MONDAY, now=NOW):
    async with sessions() as session:
        return await available_slots(session, SETTINGS, staff, service, day, now)


async def test_held_slot_disappears_and_cannot_be_taken_again(salon):
    sessions, anna, haircut = salon
    assert TEN in await slots(sessions, anna, haircut)

    booking = await hold(sessions, anna, haircut)

    assert booking.ends_at == TEN + timedelta(minutes=45)
    free = await slots(sessions, anna, haircut)
    assert TEN not in free and TEN + timedelta(minutes=30) not in free
    assert TEN + timedelta(hours=1) in free
    with pytest.raises(SlotUnavailable):
        await hold(sessions, anna, haircut)


async def test_expired_hold_frees_the_slot(salon):
    sessions, anna, haircut = salon
    await hold(sessions, anna, haircut)
    later = NOW + timedelta(minutes=16)

    assert TEN in await slots(sessions, anna, haircut, now=later)
    await hold(sessions, anna, haircut, now=later)

    async with sessions() as session:
        statuses = (await session.scalars(select(Booking.status).order_by(Booking.id))).all()
    assert statuses == ["expired", "pending"]


async def test_simultaneous_requests_give_one_booking(salon):
    sessions, anna, haircut = salon

    results = await asyncio.gather(
        *(hold(sessions, anna, haircut) for _ in range(5)), return_exceptions=True
    )

    assert sum(isinstance(r, Booking) for r in results) == 1
    assert sum(isinstance(r, SlotUnavailable) for r in results) == 4


async def test_database_rejects_overlap_even_without_the_service_check(salon):
    sessions, anna, haircut = salon
    await hold(sessions, anna, haircut)

    with pytest.raises(Exception, match="bookings_no_overlap"):
        async with sessions.begin() as session:
            session.add(
                Booking(
                    user_id=USER,
                    staff_id=anna,
                    service_id=haircut,
                    starts_at=TEN + timedelta(minutes=15),
                    ends_at=TEN + timedelta(hours=1),
                    status="confirmed",
                )
            )


async def test_time_off_day_off_and_unoffered_service_give_no_slots(salon):
    sessions, anna, haircut = salon
    async with sessions.begin() as session:
        manicure = await session.scalar(select(Service.id).where(Service.name == "Manicure"))
        session.add(
            TimeOff(staff_id=anna, starts_at=TEN - timedelta(hours=1), ends_at=TEN + timedelta(1))
        )

    assert await slots(sessions, anna, haircut) == []  # time off
    assert await slots(sessions, anna, haircut, day=date(2027, 3, 7)) == []  # Sunday
    assert await slots(sessions, anna, manicure, day=date(2027, 3, 2)) == []  # not offered


async def test_seed_is_idempotent(salon):
    sessions, _, _ = salon
    async with sessions.begin() as session:
        assert not await seed(session)
