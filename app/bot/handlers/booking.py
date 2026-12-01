"""The booking conversation: service → staff → day → time → confirm → pay.

Payment is simulated. A real provider only has to call `confirm_payment`
after it has received the money.
"""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot import keyboards as kb
from app.config import BusinessSettings
from app.db.models import Service, Staff
from app.db.users import upsert_user
from app.services import catalog
from app.services.booking import (
    SlotUnavailable,
    available_slots,
    cancel_booking,
    confirm_payment,
    find_active,
    release_hold,
    reserve,
)

router = Router()
Sessions = async_sessionmaker[AsyncSession]

CHOOSE_SERVICE = "Choose a service:"
NOTHING_TO_BOOK = "Booking is not available right now."


@router.message(Command("book"))
async def start_booking(message: Message, sessions: Sessions, settings: BusinessSettings) -> None:
    async with sessions() as session:
        items = await catalog.bookable_services(session)
    if not items:
        await message.answer(NOTHING_TO_BOOK)
        return
    await message.answer(CHOOSE_SERVICE, reply_markup=kb.services(items, settings.currency))


@router.message(Command("mybookings"))
async def my_bookings(message: Message, sessions: Sessions, settings: BusinessSettings) -> None:
    if message.from_user is None:
        return
    text, markup = await _bookings_screen(sessions, settings, message.from_user.id)
    await message.answer(text, reply_markup=markup, parse_mode=None)


@router.callback_query(kb.MyBookings.filter(), F.from_user)
async def back_to_my_bookings(
    query: CallbackQuery, sessions: Sessions, settings: BusinessSettings
) -> None:
    await _show(query, *await _bookings_screen(sessions, settings, query.from_user.id))


@router.callback_query(kb.AskCancel.filter())
async def ask_cancel(query: CallbackQuery, callback_data: kb.AskCancel) -> None:
    await _show(query, "Cancel this booking?", kb.confirm_cancel(callback_data.booking))


@router.callback_query(kb.Cancel.filter(), F.from_user)
async def cancel(
    query: CallbackQuery,
    callback_data: kb.Cancel,
    sessions: Sessions,
    settings: BusinessSettings,
) -> None:
    notice = timedelta(hours=settings.cancel_notice_hours)
    async with sessions.begin() as session:
        cancelled = await cancel_booking(
            session, callback_data.booking, query.from_user.id, datetime.now(UTC), notice
        )
    if not cancelled:
        await query.answer(
            "It is too late to cancel online. Please contact the salon.", show_alert=True
        )
        await _edit(query, *await _bookings_screen(sessions, settings, query.from_user.id))
        return
    await _show(
        query,
        "Booking cancelled. No money was charged in this demo, so there is nothing to refund.",
        None,
    )


@router.callback_query(kb.Menu.filter())
async def back_to_services(
    query: CallbackQuery, sessions: Sessions, settings: BusinessSettings
) -> None:
    async with sessions() as session:
        items = await catalog.bookable_services(session)
    await _show(query, CHOOSE_SERVICE, kb.services(items, settings.currency))


@router.callback_query(kb.PickService.filter())
async def pick_service(
    query: CallbackQuery, callback_data: kb.PickService, sessions: Sessions
) -> None:
    async with sessions() as session:
        items = await catalog.staff_for_service(session, callback_data.service)
    await _show(query, "Choose a specialist:", kb.staff(callback_data.service, items))


@router.callback_query(kb.PickStaff.filter())
async def pick_staff(
    query: CallbackQuery,
    callback_data: kb.PickStaff,
    sessions: Sessions,
    settings: BusinessSettings,
) -> None:
    service_id, staff_id = callback_data.service, callback_data.staff
    async with sessions() as session:
        items = await catalog.available_days(
            session, settings, staff_id, service_id, datetime.now(UTC)
        )
    text = "Choose a day:" if items else "No free time in the coming days."
    await _show(query, text, kb.days(service_id, staff_id, items))


@router.callback_query(kb.PickDay.filter())
async def pick_day(
    query: CallbackQuery,
    callback_data: kb.PickDay,
    sessions: Sessions,
    settings: BusinessSettings,
) -> None:
    day = date.fromisoformat(callback_data.day)
    screen = await _times_screen(
        sessions, settings, callback_data.service, callback_data.staff, day
    )
    await _show(query, *screen)


@router.callback_query(kb.PickTime.filter())
async def pick_time(
    query: CallbackQuery,
    callback_data: kb.PickTime,
    sessions: Sessions,
    settings: BusinessSettings,
) -> None:
    starts_at = _local(callback_data.at, settings)
    async with sessions() as session:
        summary = await _summary(
            session, settings, callback_data.service, callback_data.staff, starts_at
        )
    if summary is None:
        await query.answer("This option is no longer available. Use /book again.", show_alert=True)
        return
    await _show(query, f"Please confirm:\n\n{summary}", kb.confirm(callback_data, starts_at.date()))


@router.callback_query(kb.Confirm.filter(), F.from_user)
async def confirm(
    query: CallbackQuery,
    callback_data: kb.Confirm,
    sessions: Sessions,
    settings: BusinessSettings,
) -> None:
    user = query.from_user
    starts_at = _local(callback_data.at, settings)
    choice = (user.id, callback_data.staff, callback_data.service)
    try:
        async with sessions.begin() as session:
            await upsert_user(session, user.id, user.full_name, user.username)
            booking = await reserve(session, settings, *choice, starts_at, datetime.now(UTC))
    except SlotUnavailable:
        # A double tap can lose the race against its own first request.
        async with sessions() as session:
            booking = await find_active(session, *choice, starts_at, datetime.now(UTC))
        if booking is None:
            # Telegram accepts one answer per button press: the alert is that answer.
            await query.answer("Sorry, this time has just been taken.", show_alert=True)
            screen = await _times_screen(
                sessions,
                settings,
                callback_data.service,
                callback_data.staff,
                starts_at.date(),
            )
            await _edit(query, *screen)
            return

    async with sessions() as session:
        summary = await _summary(session, settings, booking.service_id, booking.staff_id, starts_at)
    if booking.status == "confirmed":
        await _show(query, _booked(summary), None)
        return
    until = booking.expires_at.astimezone(ZoneInfo(settings.business_timezone))
    await _show(
        query,
        f"🧾 Demo invoice. No money is charged.\n\n{summary}\n\n"
        f"This time is held for you until {until:%H:%M}.",
        kb.demo_payment(booking.id),
    )


@router.callback_query(kb.Pay.filter(), F.from_user)
async def pay(
    query: CallbackQuery,
    callback_data: kb.Pay,
    sessions: Sessions,
    settings: BusinessSettings,
) -> None:
    async with sessions.begin() as session:
        booking = await confirm_payment(
            session, callback_data.booking, query.from_user.id, datetime.now(UTC)
        )
    if booking is None:
        await query.answer("This hold has expired. Use /book to choose again.", show_alert=True)
        await _edit(query, "The time was not booked. Use /book to start again.", None)
        return
    async with sessions() as session:
        starts_at = booking.starts_at.astimezone(ZoneInfo(settings.business_timezone))
        summary = await _summary(session, settings, booking.service_id, booking.staff_id, starts_at)
    await _show(query, _booked(summary), None)


@router.callback_query(kb.Release.filter(), F.from_user)
async def release(query: CallbackQuery, callback_data: kb.Release, sessions: Sessions) -> None:
    async with sessions.begin() as session:
        released = await release_hold(session, callback_data.booking, query.from_user.id)
    if not released:
        await query.answer("There is nothing to cancel.", show_alert=True)
        return
    await _show(query, "Cancelled. The time is free again. Use /book to start over.", None)


def _booked(summary: str | None) -> str:
    return f"✅ Paid (demo). You are booked!\n\n{summary}\n\nSee /mybookings."


def _local(timestamp: int, settings: BusinessSettings) -> datetime:
    return datetime.fromtimestamp(timestamp, ZoneInfo(settings.business_timezone))


async def _summary(
    session: AsyncSession,
    settings: BusinessSettings,
    service_id: int,
    staff_id: int,
    starts_at: datetime,
) -> str | None:
    service = await session.get(Service, service_id)
    staff = await session.get(Staff, staff_id)
    if service is None or staff is None:
        return None
    return (
        f"{service.name} with {staff.name}\n"
        f"{starts_at:%A %d %B, %H:%M} ({service.duration_minutes} min)\n"
        f"Price: {kb.money(service.price_minor, settings.currency)}"
    )


async def _bookings_screen(
    sessions: Sessions, settings: BusinessSettings, user_id: int
) -> tuple[str, InlineKeyboardMarkup | None]:
    async with sessions() as session:
        rows = await catalog.upcoming_bookings(session, user_id, datetime.now(UTC))
    if not rows:
        return "You have no upcoming bookings. Use /book to make one.", None
    zone = ZoneInfo(settings.business_timezone)
    items = [(b.id, b.starts_at.astimezone(zone), service, staff) for b, service, staff in rows]
    lines = [
        f"• {at:%a %d %b, %H:%M}: {service.name} with {staff.name}"
        for _, at, service, staff in items
    ]
    markup = kb.my_bookings([(booking_id, at) for booking_id, at, _, _ in items])
    return "Your upcoming bookings:\n" + "\n".join(lines), markup


async def _times_screen(
    sessions: Sessions,
    settings: BusinessSettings,
    service_id: int,
    staff_id: int,
    day: date,
) -> tuple[str, InlineKeyboardMarkup]:
    async with sessions() as session:
        slots = await available_slots(
            session, settings, staff_id, service_id, day, datetime.now(UTC)
        )
    text = f"Choose a time on {day:%a %d %b}:" if slots else "No free time left on this day."
    zone = ZoneInfo(settings.business_timezone)
    return text, kb.times(service_id, staff_id, slots, zone)


async def _show(query: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None) -> None:
    """Redraws the message under the pressed button and acknowledges the press."""
    await _edit(query, text, markup)
    await query.answer()


async def _edit(query: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None) -> None:
    if isinstance(query.message, Message):
        try:
            await query.message.edit_text(text, reply_markup=markup, parse_mode=None)
        except TelegramBadRequest as error:
            if "message is not modified" not in error.message:
                raise
