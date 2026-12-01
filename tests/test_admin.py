from datetime import UTC, datetime, timedelta

import pytest
from aiogram.methods import SendMessage
from chatter import ANN, BOB, DISPATCHER, alerts, book_and_pay, buttons, edited
from sqlalchemy import select

from app.config import BusinessSettings
from app.db.models import Booking, Service, TimeOff
from app.services import catalog

OWNER = BOB.model_copy(update={"id": 900, "first_name": "Owner"})


@pytest.fixture
async def owner_chat(chat):
    original = DISPATCHER["settings"]
    DISPATCHER["settings"] = original.model_copy(update={"admin_ids": str(OWNER.id)})
    yield chat
    DISPATCHER["settings"] = original


async def screen(chat, *path):
    """Opens /admin and presses the buttons with these labels."""
    current = await chat.say("/admin", OWNER)
    for label in path:
        current = edited(await chat.tap(buttons(current)[label], OWNER))
    return current


def test_admin_ids_are_parsed_and_validated():
    assert BusinessSettings(admin_ids=" 1, 2 ,").admins == {1, 2}
    assert BusinessSettings(admin_ids="").admins == frozenset()
    with pytest.raises(ValueError):
        BusinessSettings(admin_ids="@owner")


async def test_myid(chat):
    assert (await chat.say("/myid")).text == f"Your Telegram ID: {ANN.id}"


async def test_other_users_get_nothing(owner_chat, sessions):
    await book_and_pay(owner_chat, sessions)
    for command in ("/admin", "/timeoff Anna 2030-01-01 2030-01-02", "/addservice A; 30; 1; Anna"):
        assert await owner_chat._feed(message=owner_chat._message(ANN, command)) == []

    # Buttons forged or forwarded by a non-admin do nothing either.
    assert await owner_chat.tap("adcan:1:7", ANN) == []
    assert await owner_chat.tap("adtog:1", ANN) == []
    async with sessions() as session:
        assert await session.scalar(select(Booking.status)) == "confirmed"
        assert (await session.get(Service, 1)).active
        assert await session.scalar(select(TimeOff.id)) is None


async def test_owner_sees_and_cancels_a_booking_once(owner_chat, sessions):
    await book_and_pay(owner_chat, sessions)  # moved to three days ahead
    listing = await screen(owner_chat, "Next 7 days")
    assert "Haircut with" in listing.text and "Ann" in listing.text
    assert "No bookings." in (await screen(owner_chat, "Today")).text

    (ask,) = [data for label, data in buttons(listing).items() if label.startswith("Cancel")]
    question = edited(await owner_chat.tap(ask, OWNER))
    yes = buttons(question)["Yes, cancel and notify the client"]
    first = await owner_chat.tap(yes, OWNER)
    second = await owner_chat.tap(yes, OWNER)

    notices = [m for m in first + second if isinstance(m, SendMessage)]
    assert [m.chat_id for m in notices] == [ANN.id]
    assert "had to cancel" in notices[0].text
    assert alerts(second) == ["This booking was already cancelled or is over."]
    assert "No bookings." in edited(first).text


async def test_owner_adds_and_switches_off_a_service(owner_chat, sessions):
    async def offered():
        async with sessions() as session:
            return [s.name for s in await catalog.bookable_services(session)]

    reply = await owner_chat.say("/addservice Beard trim; 30; 3500.50; anna", OWNER)
    assert reply.text == "Added: Beard trim, 30 min, 3,500.50 AMD."
    assert "Beard trim" in await offered()

    await screen(owner_chat, "Services", "Turn off Beard trim")
    assert "Beard trim" not in await offered()
    await screen(owner_chat, "Services", "Turn on Beard trim")
    assert "Beard trim" in await offered()


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("/addservice", "Usage"),
        ("/addservice haircut; 30; 10; Anna", "already exists"),
        ("/addservice X; soon; 10; Anna", "must be numbers"),
        ("/addservice X; 0; 10; Anna", "Duration must be"),
        ("/addservice X; 30; -1; Anna", "out of range"),
        ("/addservice X; 30; NaN; Anna", "out of range"),
        ("/addservice X; 30; 10; Nobody", "No specialist"),
        ("/addservice X; 30; 10; ,", "at least one specialist"),
        ("/timeoff Anna", "Usage"),
        ("/timeoff Anna tomorrow later", "Dates must look like"),
        ("/timeoff Anna 2030-01-05 2030-01-01", "before the first"),
        ("/timeoff Anna 2020-01-01 2020-01-02", "in the past"),
        ("/timeoff Anna 2030-01-01 2032-01-01", "more than a year"),
    ],
)
async def test_bad_input_is_explained(owner_chat, sessions, command, expected):
    assert expected in (await owner_chat.say(command, OWNER)).text


async def test_time_off_warns_about_bookings_and_can_be_removed(owner_chat, sessions):
    await book_and_pay(owner_chat, sessions)
    async with sessions() as session:
        booking = await session.scalar(select(Booking))
    name = "Anna" if booking.staff_id == 1 else "Mariam"
    first = datetime.now(UTC).date()
    last = first + timedelta(days=10)

    reply = await owner_chat.say(f"/timeoff {name} {first} {last}", OWNER)

    assert "NOT cancelled" in reply.text and "Ann" in reply.text
    listing = await screen(owner_chat, "Time off")
    assert f"{name}: {first:%d %b %Y} to {last:%d %b %Y}" in listing.text
    (remove,) = [data for label, data in buttons(listing).items() if label.startswith("Remove")]
    assert "None planned." in edited(await owner_chat.tap(remove, OWNER)).text
