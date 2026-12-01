from aiogram import Dispatcher
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.handlers import admin, booking, start
from app.config import BusinessSettings


def build_dispatcher(
    sessions: async_sessionmaker[AsyncSession] | None, settings: BusinessSettings
) -> Dispatcher:
    dispatcher = Dispatcher(sessions=sessions, settings=settings)
    dispatcher.include_routers(start.router, admin.router, booking.router)
    return dispatcher
