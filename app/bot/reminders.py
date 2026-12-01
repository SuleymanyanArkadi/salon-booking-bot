import asyncio
import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import BusinessSettings
from app.services.reminders import claim_due, unclaim

CHECK_EVERY_SECONDS = 60
log = logging.getLogger(__name__)


async def send_due(
    bot: Bot,
    sessions: async_sessionmaker[AsyncSession],
    settings: BusinessSettings,
    now: datetime,
) -> None:
    async with sessions.begin() as session:
        due = await claim_due(session, now, timedelta(hours=settings.reminder_hours))

    zone = ZoneInfo(settings.business_timezone)
    for item in due:
        text = (
            f"⏰ Reminder: {item.service} with {item.staff} on "
            f"{item.starts_at.astimezone(zone):%a %d %b at %H:%M}.\n"
            "Plans changed? Cancel it in /mybookings."
        )
        try:
            await bot.send_message(item.user_id, text, parse_mode=None)
        except (TelegramForbiddenError, TelegramBadRequest):
            # The client blocked the bot or the chat is gone: retrying cannot help.
            log.warning("Reminder for booking %s cannot be delivered", item.booking_id)
        except Exception:
            log.exception("Reminder for booking %s failed, will retry", item.booking_id)
            async with sessions.begin() as session:
                await unclaim(session, item.booking_id)


async def run_reminders(
    bot: Bot, sessions: async_sessionmaker[AsyncSession], settings: BusinessSettings
) -> None:
    while True:
        try:
            await send_due(bot, sessions, settings, datetime.now(UTC))
        except Exception:
            log.exception("Reminder check failed")
        await asyncio.sleep(CHECK_EVERY_SECONDS)
