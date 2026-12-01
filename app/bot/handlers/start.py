from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.users import upsert_user

router = Router()


@router.message(CommandStart())
async def start(message: Message, sessions: async_sessionmaker[AsyncSession]) -> None:
    user = message.from_user
    if user is None:
        return
    async with sessions.begin() as session:
        await upsert_user(session, user.id, user.full_name, user.username)
    await message.answer(
        f"Hi, {user.first_name}! Use /book to make an appointment or /mybookings to see yours.",
        parse_mode=None,
    )
