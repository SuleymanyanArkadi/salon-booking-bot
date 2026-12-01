"""Inline keyboards. Each button carries the whole selection, so no chat state is stored."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.db.models import Service, Staff


class Menu(CallbackData, prefix="menu"):
    pass


class PickService(CallbackData, prefix="svc"):
    service: int


class PickStaff(CallbackData, prefix="stf"):
    service: int
    staff: int


class PickDay(CallbackData, prefix="day"):
    service: int
    staff: int
    day: str  # YYYY-MM-DD


class PickTime(CallbackData, prefix="time"):
    service: int
    staff: int
    at: int  # Unix time


class Confirm(CallbackData, prefix="ok"):
    service: int
    staff: int
    at: int


class Pay(CallbackData, prefix="pay"):
    booking: int


class Release(CallbackData, prefix="rel"):
    booking: int


class MyBookings(CallbackData, prefix="mine"):
    pass


class AskCancel(CallbackData, prefix="ask"):
    booking: int


class Cancel(CallbackData, prefix="cancel"):
    booking: int


def money(minor: int, currency: str) -> str:
    amount = f"{minor / 100:,.2f}".removesuffix(".00")
    return f"{amount} {currency}"


def services(items: list[Service], currency: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in items:
        builder.button(
            text=f"{item.name} · {item.duration_minutes} min · {money(item.price_minor, currency)}",
            callback_data=PickService(service=item.id),
        )
    return builder.adjust(1).as_markup()


def staff(service_id: int, items: list[Staff]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in items:
        builder.button(text=item.name, callback_data=PickStaff(service=service_id, staff=item.id))
    builder.button(text="« Back", callback_data=Menu())
    return builder.adjust(1).as_markup()


def days(service_id: int, staff_id: int, items: list[date]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in items:
        builder.button(
            text=f"{item:%a %d %b}",
            callback_data=PickDay(service=service_id, staff=staff_id, day=item.isoformat()),
        )
    builder.button(text="« Back", callback_data=PickService(service=service_id))
    return builder.adjust(*_rows(len(items), 3), 1).as_markup()


def times(
    service_id: int, staff_id: int, items: list[datetime], zone: ZoneInfo
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in items:
        builder.button(
            text=f"{item.astimezone(zone):%H:%M}",
            callback_data=PickTime(service=service_id, staff=staff_id, at=int(item.timestamp())),
        )
    builder.button(text="« Back", callback_data=PickStaff(service=service_id, staff=staff_id))
    return builder.adjust(*_rows(len(items), 4), 1).as_markup()


def confirm(choice: PickTime, day: date) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="✅ Confirm",
        callback_data=Confirm(service=choice.service, staff=choice.staff, at=choice.at),
    )
    builder.button(
        text="« Back",
        callback_data=PickDay(service=choice.service, staff=choice.staff, day=day.isoformat()),
    )
    return builder.adjust(1).as_markup()


def demo_payment(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="💳 Pay (demo)", callback_data=Pay(booking=booking_id))
    builder.button(text="Cancel", callback_data=Release(booking=booking_id))
    return builder.adjust(1).as_markup()


def my_bookings(items: list[tuple[int, datetime]]) -> InlineKeyboardMarkup:
    """One cancel button per booking; times are already in the business timezone."""
    builder = InlineKeyboardBuilder()
    for booking_id, starts_at in items:
        builder.button(
            text=f"Cancel {starts_at:%a %d %b %H:%M}",
            callback_data=AskCancel(booking=booking_id),
        )
    return builder.adjust(1).as_markup()


def confirm_cancel(booking_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Yes, cancel it", callback_data=Cancel(booking=booking_id))
    builder.button(text="« Keep it", callback_data=MyBookings())
    return builder.adjust(1).as_markup()


def _rows(count: int, width: int) -> list[int]:
    full, rest = divmod(count, width)
    return [width] * full + ([rest] if rest else [])
