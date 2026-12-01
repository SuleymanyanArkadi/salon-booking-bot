"""What the salon owner can do. Invalid input raises ValueError with a readable message."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Service, Staff, TimeOff, User, staff_services

MAX_DURATION_MINUTES = 12 * 60
MAX_PRICE_MINOR = 2_000_000_000
MAX_TIME_OFF_DAYS = 366


@dataclass(frozen=True)
class Visit:
    booking_id: int
    user_id: int
    client: str
    starts_at: datetime
    service: str
    staff: str


def _visits():
    return (
        select(
            Booking.id, Booking.user_id, User.full_name, Booking.starts_at, Service.name, Staff.name
        )
        .join(User, User.telegram_id == Booking.user_id)
        .join(Service, Service.id == Booking.service_id)
        .join(Staff, Staff.id == Booking.staff_id)
        .order_by(Booking.starts_at)
    )


async def visits_between(session: AsyncSession, start: datetime, end: datetime) -> list[Visit]:
    """Confirmed bookings that have not finished before `start` and begin before `end`."""
    query = _visits().where(
        Booking.status == "confirmed", Booking.ends_at > start, Booking.starts_at < end
    )
    return [Visit(*row) for row in await session.execute(query)]


async def cancel_by_salon(session: AsyncSession, booking_id: int, now: datetime) -> Visit | None:
    """Cancels a confirmed booking that has not finished. None if nothing changed."""
    changed = await session.scalar(
        update(Booking)
        .where(Booking.id == booking_id, Booking.status == "confirmed", Booking.ends_at > now)
        .values(status="cancelled")
        .returning(Booking.id)
    )
    if changed is None:
        return None
    row = (await session.execute(_visits().where(Booking.id == booking_id))).one()
    return Visit(*row)


async def all_services(session: AsyncSession) -> list[Service]:
    return list(await session.scalars(select(Service).order_by(Service.id)))


async def toggle_service(session: AsyncSession, service_id: int) -> None:
    await session.execute(
        update(Service).where(Service.id == service_id).values(active=~Service.active)
    )


async def add_service(
    session: AsyncSession, name: str, minutes: str, price: str, staff_names: str
) -> Service:
    name = name.strip()
    if not 0 < len(name) <= 100:
        raise ValueError("The name must be 1 to 100 characters.")
    if await session.scalar(select(Service.id).where(func.lower(Service.name) == name.lower())):
        raise ValueError("A service with this name already exists.")
    try:
        duration = int(minutes)
        price_minor = Decimal(price.strip()) * 100
    except (ValueError, InvalidOperation):
        raise ValueError("Duration and price must be numbers.") from None
    if not 0 < duration <= MAX_DURATION_MINUTES:
        raise ValueError(f"Duration must be 1 to {MAX_DURATION_MINUTES} minutes.")
    if not (price_minor.is_finite() and 0 <= price_minor <= MAX_PRICE_MINOR):
        raise ValueError("The price is out of range.")

    people = [await _staff_by_name(session, n) for n in staff_names.split(",") if n.strip()]
    if not people:
        raise ValueError("Name at least one specialist who does this service.")

    service = Service(name=name, duration_minutes=duration, price_minor=int(price_minor))
    session.add(service)
    await session.flush()
    await session.execute(
        insert(staff_services),
        [{"staff_id": pid, "service_id": service.id} for pid in {p.id for p in people}],
    )
    return service


async def add_time_off(
    session: AsyncSession, staff_name: str, first: str, last: str, zone: ZoneInfo, now: datetime
) -> list[Visit]:
    """Blocks whole local days, both ends included.

    Existing bookings are not cancelled; they are returned for the admin to decide.
    """
    staff = await _staff_by_name(session, staff_name)
    try:
        first_day, last_day = date.fromisoformat(first), date.fromisoformat(last)
    except ValueError:
        raise ValueError("Dates must look like 2027-03-01.") from None
    if last_day < first_day:
        raise ValueError("The last day is before the first one.")
    if (last_day - first_day).days >= MAX_TIME_OFF_DAYS:
        raise ValueError("That is more than a year.")

    starts_at = datetime.combine(first_day, time(), zone)
    ends_at = datetime.combine(last_day + timedelta(days=1), time(), zone)
    if ends_at <= now:
        raise ValueError("These dates are in the past.")
    session.add(TimeOff(staff_id=staff.id, starts_at=starts_at, ends_at=ends_at))
    query = _visits().where(
        Booking.staff_id == staff.id,
        Booking.status == "confirmed",
        Booking.starts_at < ends_at,
        Booking.ends_at > max(starts_at, now),
    )
    return [Visit(*row) for row in await session.execute(query)]


async def upcoming_time_off(session: AsyncSession, now: datetime) -> list[tuple[TimeOff, str]]:
    query = (
        select(TimeOff, Staff.name)
        .join(Staff, Staff.id == TimeOff.staff_id)
        .where(TimeOff.ends_at > now)
        .order_by(TimeOff.starts_at)
    )
    return [(row[0], row[1]) for row in await session.execute(query)]


async def remove_time_off(session: AsyncSession, time_off_id: int) -> None:
    await session.execute(delete(TimeOff).where(TimeOff.id == time_off_id))


async def _staff_by_name(session: AsyncSession, name: str) -> Staff:
    name = name.strip()
    staff = await session.scalar(select(Staff).where(func.lower(Staff.name) == name.lower()))
    if staff is None:
        known = ", ".join(await session.scalars(select(Staff.name).order_by(Staff.name)))
        raise ValueError(f"No specialist called {name!r}. Known: {known}.")
    return staff
