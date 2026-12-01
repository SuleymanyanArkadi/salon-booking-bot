import asyncio
import logging

from aiogram import Bot, Dispatcher
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot.handlers import start
from app.config import Settings


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    bot = Bot(settings.bot_token.get_secret_value())
    dispatcher = Dispatcher(sessions=async_sessionmaker(engine))
    dispatcher.include_router(start.router)
    try:
        await dispatcher.start_polling(bot)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
