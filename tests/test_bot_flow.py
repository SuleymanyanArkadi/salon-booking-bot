"""Drives the real dispatcher with fake Telegram updates and records what the bot sends."""

from datetime import UTC, datetime

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update, User
from sqlalchemy import select

from app.bot.dispatcher import build_dispatcher
from app.config import BusinessSettings
from app.db.models import Booking
from app.seed import seed

ANN = User(id=42, is_bot=False, first_name="Ann")
BOB = User(id=43, is_bot=False, first_name="Bob")


class RecordingSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.sent = []

    async def make_request(self, bot, method, timeout=None):  # noqa: ASYNC109 (aiogram API)
        self.sent.append(method)
        return True

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def close(self) -> None:
        pass


# Routers can be attached only once, so the dispatcher is shared by the tests.
DISPATCHER = build_dispatcher(None, BusinessSettings(business_timezone="Asia/Yerevan"))


class Chatter:
    def __init__(self) -> None:
        self.session = RecordingSession()
        self.bot = Bot("123456:TEST", session=self.session)
        self.updates = 0

    def _message(self, user: User, text: str) -> Message:
        chat = Chat(id=user.id, type="private")
        return Message(message_id=1, date=datetime.now(UTC), chat=chat, from_user=user, text=text)

    async def _feed(self, **event) -> list:
        self.updates += 1
        self.session.sent.clear()
        await DISPATCHER.feed_update(self.bot, Update(update_id=self.updates, **event))
        return list(self.session.sent)

    async def say(self, text: str, user: User = ANN):
        sent = await self._feed(message=self._message(user, text))
        return next(m for m in sent if isinstance(m, SendMessage))

    async def tap(self, data: str, user: User = ANN) -> list:
        query = CallbackQuery(
            id="1", from_user=user, chat_instance="1", data=data, message=self._message(user, "-")
        )
        return await self._feed(callback_query=query)


def edited(sent: list) -> EditMessageText:
    return next(m for m in sent if isinstance(m, EditMessageText))


def first_button(method) -> str:
    return method.reply_markup.inline_keyboard[0][0].callback_data


@pytest.fixture
async def chat(sessions):
    async with sessions.begin() as session:
        await seed(session)
    DISPATCHER["sessions"] = sessions
    return Chatter()


async def walk_to_confirmation(chat: Chatter, user: User) -> str:
    """Presses the first button on every screen and returns the Confirm button."""
    screen = await chat.say("/book", user)
    for _ in range(4):  # service, specialist, day, time
        screen = edited(await chat.tap(first_button(screen), user))
    assert screen.text.startswith("Please confirm:")
    return first_button(screen)


async def bookings(sessions) -> list[tuple[int, str]]:
    async with sessions() as session:
        rows = await session.execute(select(Booking.user_id, Booking.status))
        return [tuple(row) for row in rows]


async def test_full_flow_books_once_even_if_confirm_is_pressed_twice(chat, sessions):
    button = await walk_to_confirmation(chat, ANN)

    first = edited(await chat.tap(button))
    second = edited(await chat.tap(button))

    assert "You are booked" in first.text and "You are booked" in second.text
    assert await bookings(sessions) == [(ANN.id, "confirmed")]
    assert "Haircut with" in (await chat.say("/mybookings")).text


async def test_second_client_is_told_the_time_is_taken(chat, sessions):
    ann_button = await walk_to_confirmation(chat, ANN)
    bob_button = await walk_to_confirmation(chat, BOB)
    await chat.tap(ann_button, ANN)

    sent = await chat.tap(bob_button, BOB)

    answers = [(m.text, m.show_alert) for m in sent if isinstance(m, AnswerCallbackQuery)]
    assert answers == [("Sorry, this time has just been taken.", True)]
    assert "Choose a time" in edited(sent).text
    assert await bookings(sessions) == [(ANN.id, "confirmed")]


async def test_no_bookings_yet(chat):
    assert "no upcoming bookings" in (await chat.say("/mybookings")).text
