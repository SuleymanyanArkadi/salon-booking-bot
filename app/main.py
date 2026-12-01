import asyncio
import contextlib
import logging

from aiogram import Bot
from aiogram.types import BotCommand
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot.dispatcher import build_dispatcher
from app.bot.reminders import run_reminders
from app.config import Settings


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    bot = Bot(settings.bot_token.get_secret_value())
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    dispatcher = build_dispatcher(sessions, settings)
    reminders = asyncio.create_task(run_reminders(bot, sessions, settings))
    try:
        await bot.set_my_commands(
            [
                BotCommand(command="book", description="Book an appointment"),
                BotCommand(command="mybookings", description="My upcoming bookings"),
            ]
        )
        await dispatcher.start_polling(bot)
    finally:
        reminders.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reminders
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
