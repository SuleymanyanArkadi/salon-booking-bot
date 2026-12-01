"""The client's side of the conversation."""

from datetime import UTC, datetime, timedelta

from aiogram.methods import AnswerCallbackQuery
from chatter import (
    ANN,
    BOB,
    alerts,
    book_and_pay,
    bookings,
    buttons,
    edited,
    move_booking,
    reach_invoice,
    walk_to_confirmation,
)
from sqlalchemy import update

from app.db.models import Booking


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
