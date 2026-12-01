"""Drives the real dispatcher with fake Telegram updates and records what the bot sends."""

from datetime import UTC, datetime, timedelta

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update, User
from sqlalchemy import select, update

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


def buttons(method) -> dict[str, str]:
    return {b.text: b.callback_data for row in method.reply_markup.inline_keyboard for b in row}


def alerts(sent: list) -> list[str]:
    return [m.text for m in sent if isinstance(m, AnswerCallbackQuery) and m.show_alert]


async def reach_invoice(chat: Chatter, user: User = ANN) -> dict[str, str]:
    button = await walk_to_confirmation(chat, user)
    invoice = edited(await chat.tap(button, user))
    assert "No money is charged" in invoice.text
    return buttons(invoice)


async def test_booking_is_confirmed_only_after_payment(chat, sessions):
    confirm = await walk_to_confirmation(chat, ANN)
    invoice = buttons(edited(await chat.tap(confirm)))
    assert await bookings(sessions) == [(ANN.id, "pending")]
    assert "no upcoming bookings" in (await chat.say("/mybookings")).text

    # Pressing Confirm again shows the same invoice, not a second hold.
    assert buttons(edited(await chat.tap(confirm))) == invoice

    first = edited(await chat.tap(invoice["💳 Pay (demo)"]))
    second = edited(await chat.tap(invoice["💳 Pay (demo)"]))

    assert "You are booked" in first.text and "You are booked" in second.text
    assert await bookings(sessions) == [(ANN.id, "confirmed")]
    assert "Haircut with" in (await chat.say("/mybookings")).text


async def test_cancel_frees_the_time_but_never_a_paid_booking(chat, sessions):
    invoice = await reach_invoice(chat)
    await chat.tap(invoice["Cancel"])
    assert await bookings(sessions) == [(ANN.id, "cancelled")]
    assert alerts(await chat.tap(invoice["💳 Pay (demo)"]))

    invoice = await reach_invoice(chat)
    await chat.tap(invoice["💳 Pay (demo)"])
    assert alerts(await chat.tap(invoice["Cancel"])) == ["There is nothing to cancel."]
    assert (await bookings(sessions))[-1] == (ANN.id, "confirmed")


async def test_expired_hold_cannot_be_paid(chat, sessions):
    invoice = await reach_invoice(chat)
    async with sessions.begin() as session:
        await session.execute(update(Booking).values(expires_at=datetime.now(UTC)))

    sent = await chat.tap(invoice["💳 Pay (demo)"])

    assert alerts(sent) == ["This hold has expired. Use /book to choose again."]
    assert (await bookings(sessions)) == [(ANN.id, "pending")]


async def test_another_user_cannot_pay_or_cancel_my_hold(chat, sessions):
    invoice = await reach_invoice(chat)

    assert alerts(await chat.tap(invoice["💳 Pay (demo)"], BOB))
    assert alerts(await chat.tap(invoice["Cancel"], BOB))
    assert await bookings(sessions) == [(ANN.id, "pending")]


async def test_a_client_keeps_only_one_unpaid_hold(chat, sessions):
    await reach_invoice(chat)
    await reach_invoice(chat)  # the first free time is now a different one

    assert sorted(status for _, status in await bookings(sessions)) == ["cancelled", "pending"]


async def test_second_client_is_told_the_time_is_taken(chat, sessions):
    ann_button = await walk_to_confirmation(chat, ANN)
    bob_button = await walk_to_confirmation(chat, BOB)
    await chat.tap(ann_button, ANN)

    sent = await chat.tap(bob_button, BOB)

    answers = [(m.text, m.show_alert) for m in sent if isinstance(m, AnswerCallbackQuery)]
    assert answers == [("Sorry, this time has just been taken.", True)]
    assert "Choose a time" in edited(sent).text
    assert await bookings(sessions) == [(ANN.id, "pending")]


async def move_booking(sessions, starts_in: timedelta) -> None:
    async with sessions.begin() as session:
        starts_at = datetime.now(UTC) + starts_in
        await session.execute(
            update(Booking).values(starts_at=starts_at, ends_at=starts_at + timedelta(hours=1))
        )


async def book_and_pay(chat: Chatter, sessions) -> dict[str, str]:
    invoice = await reach_invoice(chat)
    await chat.tap(invoice["💳 Pay (demo)"])
    # The first free slot may be minutes away, so the result would depend on the clock.
    await move_booking(sessions, timedelta(days=3))
    return buttons(await chat.say("/mybookings"))


async def test_client_cancels_after_confirming(chat, sessions):
    (ask,) = (await book_and_pay(chat, sessions)).values()
    question = buttons(edited(await chat.tap(ask)))

    kept = edited(await chat.tap(question["« Keep it"]))
    assert "Your upcoming bookings" in kept.text
    assert await bookings(sessions) == [(ANN.id, "confirmed")]

    first = edited(await chat.tap(question["Yes, cancel it"]))
    second = edited(await chat.tap(question["Yes, cancel it"]))
    assert "Booking cancelled" in first.text and "Booking cancelled" in second.text
    assert await bookings(sessions) == [(ANN.id, "cancelled")]
    assert "no upcoming bookings" in (await chat.say("/mybookings")).text


async def test_cannot_cancel_late_or_someone_elses_booking(chat, sessions):
    (ask,) = (await book_and_pay(chat, sessions)).values()
    yes = buttons(edited(await chat.tap(ask)))["Yes, cancel it"]
    assert alerts(await chat.tap(yes, BOB))

    await move_booking(sessions, timedelta(hours=1))

    assert alerts(await chat.tap(yes)) == [
        "It is too late to cancel online. Please contact the salon."
    ]
    assert await bookings(sessions) == [(ANN.id, "confirmed")]


async def test_no_bookings_yet(chat):
    assert "no upcoming bookings" in (await chat.say("/mybookings")).text
