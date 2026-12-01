from aiogram import Router
from aiogram.filters import Command, CommandStart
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


@router.message(Command("myid"))
async def my_id(message: Message) -> None:
    if message.from_user:
        await message.answer(f"Your Telegram ID: {message.from_user.id}", parse_mode=None)
