from aiogram import Dispatcher
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.handlers import booking, start
from app.config import BusinessSettings


def build_dispatcher(
    sessions: async_sessionmaker[AsyncSession] | None, settings: BusinessSettings
) -> Dispatcher:
    dispatcher = Dispatcher(sessions=sessions, settings=settings)
    dispatcher.include_routers(start.router, booking.router)
    return dispatcher
