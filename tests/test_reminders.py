from datetime import UTC, datetime, timedelta

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError
from aiogram.methods import SendMessage
from sqlalchemy import select

from app.bot.reminders import send_due
from app.config import BusinessSettings
from app.db.models import Booking, Service, Staff
from app.db.users import upsert_user
from app.seed import seed

SETTINGS = BusinessSettings(
    business_timezone="Asia/Yerevan", reminder_hours=24, cancel_notice_hours=2
)
NOW = datetime(2027, 3, 1, 6, tzinfo=UTC)  # Monday 10:00 in Yerevan
USER = 42


class FakeBot:
    def __init__(self, error: type[Exception] | None = None) -> None:
        self.error = error
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id, text, **kwargs):
        if self.error:
            raise self.error(method=SendMessage(chat_id=chat_id, text=text), message="boom")
        self.sent.append((chat_id, text))


@pytest.fixture
async def add_booking(sessions):
    async with sessions.begin() as session:
        await seed(session)
        await upsert_user(session, USER, "Ann", None)

    async def add(starts_in: timedelta, booked_ago=timedelta(days=3), status="confirmed"):
        async with sessions.begin() as session:
            starts_at = NOW + starts_in
            session.add(
                Booking(
                    user_id=USER,
                    staff_id=await session.scalar(select(Staff.id).where(Staff.name == "Anna")),
                    service_id=await session.scalar(
                        select(Service.id).where(Service.name == "Haircut")
                    ),
                    starts_at=starts_at,
                    ends_at=starts_at + timedelta(minutes=45),
                    status=status,
                    created_at=NOW - booked_ago,
                )
            )

    return add


async def test_reminds_once(sessions, add_booking):
    await add_booking(timedelta(hours=23))
    bot = FakeBot()

    await send_due(bot, sessions, SETTINGS, NOW)
    await send_due(bot, sessions, SETTINGS, NOW + timedelta(minutes=1))

    assert [chat for chat, _ in bot.sent] == [USER]
    assert "Haircut with Anna on Tue 02 Mar at 09:00" in bot.sent[0][1]


@pytest.mark.parametrize(
    "booking",
    [
        {"starts_in": timedelta(hours=25)},  # not yet
        {"starts_in": timedelta(hours=-1)},  # already started
        {"starts_in": timedelta(hours=5), "booked_ago": timedelta(hours=1)},  # just booked
        {"starts_in": timedelta(hours=5), "status": "cancelled"},
        {"starts_in": timedelta(hours=5), "status": "pending"},
    ],
)
async def test_does_not_remind(sessions, add_booking, booking):
    await add_booking(**booking)
    bot = FakeBot()

    await send_due(bot, sessions, SETTINGS, NOW)

    assert bot.sent == []


async def test_temporary_failure_is_retried(sessions, add_booking):
    await add_booking(timedelta(hours=23))

    await send_due(FakeBot(TelegramNetworkError), sessions, SETTINGS, NOW)
    bot = FakeBot()
    await send_due(bot, sessions, SETTINGS, NOW)

    assert len(bot.sent) == 1


async def test_blocked_bot_is_not_retried(sessions, add_booking):
    await add_booking(timedelta(hours=23))

    await send_due(FakeBot(TelegramForbiddenError), sessions, SETTINGS, NOW)
    bot = FakeBot()
    await send_due(bot, sessions, SETTINGS, NOW)

    assert bot.sent == []
