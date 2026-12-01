"""The salon owner's side, available to the Telegram IDs in ADMIN_IDS."""

import logging
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject, Filter
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, TelegramObject
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.keyboards import money
from app.config import BusinessSettings
from app.services import admin

LIST_LIMIT = 30  # keeps messages and keyboards within Telegram's limits
ADD_SERVICE_HELP = "/addservice Name; minutes; price; Anna, Mariam"
TIME_OFF_HELP = "/timeoff Anna 2027-03-01 2027-03-05"
log = logging.getLogger(__name__)
Sessions = async_sessionmaker[AsyncSession]


class IsAdmin(Filter):
    async def __call__(self, event: TelegramObject, settings: BusinessSettings) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and user.id in settings.admins


router = Router()
# Client names must not appear in group chats.
router.message.filter(IsAdmin(), F.chat.type == "private")
router.callback_query.filter(IsAdmin(), F.message.chat.type == "private")


class Menu(CallbackData, prefix="adm"):
    pass


class Visits(CallbackData, prefix="advis"):
    days: int


class AskCancel(CallbackData, prefix="adask"):
    booking: int
    days: int


class Cancel(CallbackData, prefix="adcan"):
    booking: int
    days: int


class Services(CallbackData, prefix="adsvc"):
    pass


class Toggle(CallbackData, prefix="adtog"):
    service: int


class TimeOffList(CallbackData, prefix="adoff"):
    pass


class RemoveTimeOff(CallbackData, prefix="adrm"):
    id: int


Screen = tuple[str, InlineKeyboardMarkup]


def _keyboard(buttons: list[tuple[str, CallbackData]]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for text, data in buttons:
        builder.button(text=text, callback_data=data)
    return builder.adjust(1).as_markup()


def _menu() -> Screen:
    return "Admin panel", _keyboard(
        [
            ("Today", Visits(days=1)),
            ("Next 7 days", Visits(days=7)),
            ("Services", Services()),
            ("Time off", TimeOffList()),
        ]
    )


def _more(items: list) -> str:
    hidden = len(items) - LIST_LIMIT
    return f"\n…and {hidden} more" if hidden > 0 else ""


async def _visits_screen(sessions: Sessions, settings: BusinessSettings, days: int) -> Screen:
    zone = ZoneInfo(settings.business_timezone)
    now = datetime.now(UTC)
    end = datetime.combine(now.astimezone(zone).date() + timedelta(days=days), time(), zone)
    async with sessions() as session:
        visits = await admin.visits_between(session, now, end)

    title = "Today" if days == 1 else f"Next {days} days"
    lines, buttons = [], []
    for v in visits[:LIST_LIMIT]:
        at = v.starts_at.astimezone(zone)
        lines.append(f"• {at:%a %d %b %H:%M}: {v.service} with {v.staff}, {v.client}")
        buttons.append(
            (f"Cancel {at:%d %b %H:%M} {v.staff}", AskCancel(booking=v.booking_id, days=days))
        )
    body = "\n".join(lines) + _more(visits) if visits else "No bookings."
    return f"{title}\n\n{body}", _keyboard([*buttons, ("« Menu", Menu())])


async def _services_screen(sessions: Sessions, settings: BusinessSettings) -> Screen:
    async with sessions() as session:
        services = await admin.all_services(session)
    lines, buttons = [], []
    for s in services[:LIST_LIMIT]:
        state = "on" if s.active else "off"
        price = money(s.price_minor, settings.currency)
        lines.append(f"• {s.name}: {s.duration_minutes} min, {price} ({state})")
        verb = "Turn off" if s.active else "Turn on"
        buttons.append((f"{verb} {s.name}", Toggle(service=s.id)))
    body = "\n".join(lines) + _more(services) if services else "No services yet."
    text = f"Services\n\n{body}\n\nAdd one:\n{ADD_SERVICE_HELP}"
    return text, _keyboard([*buttons, ("« Menu", Menu())])


async def _time_off_screen(sessions: Sessions, settings: BusinessSettings) -> Screen:
    zone = ZoneInfo(settings.business_timezone)
    async with sessions() as session:
        rows = await admin.upcoming_time_off(session, datetime.now(UTC))
    lines, buttons = [], []
    for item, name in rows[:LIST_LIMIT]:
        first = item.starts_at.astimezone(zone).date()
        last = (item.ends_at.astimezone(zone) - timedelta(seconds=1)).date()
        lines.append(f"• {name}: {first:%d %b %Y} to {last:%d %b %Y}")
        buttons.append((f"Remove {name} {first:%d %b}", RemoveTimeOff(id=item.id)))
    body = "\n".join(lines) + _more(rows) if rows else "None planned."
    text = f"Time off\n\n{body}\n\nAdd (both days included):\n{TIME_OFF_HELP}"
    return text, _keyboard([*buttons, ("« Menu", Menu())])


@router.message(Command("admin"))
async def open_menu(message: Message) -> None:
    text, markup = _menu()
    await message.answer(text, reply_markup=markup, parse_mode=None)


@router.message(Command("addservice"))
async def add_service(
    message: Message, command: CommandObject, sessions: Sessions, settings: BusinessSettings
) -> None:
    parts = (command.args or "").split(";")
    if len(parts) != 4:
        await message.answer(f"Usage:\n{ADD_SERVICE_HELP}", parse_mode=None)
        return
    try:
        async with sessions.begin() as session:
            service = await admin.add_service(session, *parts)
    except ValueError as error:
        await message.answer(str(error), parse_mode=None)
        return
    price = money(service.price_minor, settings.currency)
    await message.answer(
        f"Added: {service.name}, {service.duration_minutes} min, {price}.", parse_mode=None
    )


@router.message(Command("timeoff"))
async def add_time_off(
    message: Message, command: CommandObject, sessions: Sessions, settings: BusinessSettings
) -> None:
    # The name may contain spaces; the last two words are the dates.
    parts = (command.args or "").rsplit(maxsplit=2)
    if len(parts) != 3:
        await message.answer(f"Usage:\n{TIME_OFF_HELP}", parse_mode=None)
        return
    zone = ZoneInfo(settings.business_timezone)
    try:
        async with sessions.begin() as session:
            conflicts = await admin.add_time_off(session, *parts, zone, datetime.now(UTC))
    except ValueError as error:
        await message.answer(str(error), parse_mode=None)
        return

    text = "Time off saved."
    if conflicts:
        lines = [
            f"• {v.starts_at.astimezone(zone):%a %d %b %H:%M}: {v.service}, {v.client}"
            for v in conflicts[:LIST_LIMIT]
        ]
        text += (
            "\n\nThese bookings fall into it and were NOT cancelled:\n"
            + "\n".join(lines)
            + _more(conflicts)
            + "\n\nCancel them in /admin if needed."
        )
    await message.answer(text, parse_mode=None)


@router.callback_query(Menu.filter())
async def back_to_menu(query: CallbackQuery) -> None:
    await _show(query, _menu())


@router.callback_query(Visits.filter())
async def show_visits(
    query: CallbackQuery, callback_data: Visits, sessions: Sessions, settings: BusinessSettings
) -> None:
    await _show(query, await _visits_screen(sessions, settings, callback_data.days))


@router.callback_query(AskCancel.filter())
async def ask_cancel(query: CallbackQuery, callback_data: AskCancel) -> None:
    markup = _keyboard(
        [
            (
                "Yes, cancel and notify the client",
                Cancel(booking=callback_data.booking, days=callback_data.days),
            ),
            ("« Keep it", Visits(days=callback_data.days)),
        ]
    )
    await _show(query, ("Cancel this booking?", markup))


@router.callback_query(Cancel.filter())
async def cancel(
    query: CallbackQuery,
    callback_data: Cancel,
    bot: Bot,
    sessions: Sessions,
    settings: BusinessSettings,
) -> None:
    async with sessions.begin() as session:
        visit = await admin.cancel_by_salon(session, callback_data.booking, datetime.now(UTC))

    alert = None
    if visit is None:
        alert = "This booking was already cancelled or is over."
    else:
        at = visit.starts_at.astimezone(ZoneInfo(settings.business_timezone))
        try:
            await bot.send_message(
                visit.user_id,
                f"Sorry, the salon had to cancel your booking: {visit.service} with "
                f"{visit.staff} on {at:%a %d %b at %H:%M}.\nUse /book to choose another time.",
                parse_mode=None,
            )
        except TelegramAPIError:
            log.warning("Could not notify the client of booking %s", visit.booking_id)
            alert = f"Cancelled, but {visit.client} could not be notified."

    await _show(query, await _visits_screen(sessions, settings, callback_data.days), alert)


@router.callback_query(Services.filter())
async def show_services(
    query: CallbackQuery, sessions: Sessions, settings: BusinessSettings
) -> None:
    await _show(query, await _services_screen(sessions, settings))


@router.callback_query(Toggle.filter())
async def toggle(
    query: CallbackQuery, callback_data: Toggle, sessions: Sessions, settings: BusinessSettings
) -> None:
    async with sessions.begin() as session:
        await admin.toggle_service(session, callback_data.service)
    await _show(query, await _services_screen(sessions, settings))


@router.callback_query(TimeOffList.filter())
async def show_time_off(
    query: CallbackQuery, sessions: Sessions, settings: BusinessSettings
) -> None:
    await _show(query, await _time_off_screen(sessions, settings))


@router.callback_query(RemoveTimeOff.filter())
async def remove_time_off(
    query: CallbackQuery,
    callback_data: RemoveTimeOff,
    sessions: Sessions,
    settings: BusinessSettings,
) -> None:
    async with sessions.begin() as session:
        await admin.remove_time_off(session, callback_data.id)
    await _show(query, await _time_off_screen(sessions, settings))


async def _show(query: CallbackQuery, screen: Screen, alert: str | None = None) -> None:
    """Redraws the panel and answers the press, once."""
    text, markup = screen
    if isinstance(query.message, Message):
        try:
            await query.message.edit_text(text, reply_markup=markup, parse_mode=None)
        except TelegramBadRequest as error:
            if "message is not modified" not in error.message:
                raise
    await query.answer(alert, show_alert=alert is not None)
