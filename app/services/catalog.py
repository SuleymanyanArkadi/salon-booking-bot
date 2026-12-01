"""Read queries behind the booking screens."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import BusinessSettings
from app.db.models import Booking, Service, Staff, staff_services
from app.services.booking import available_slots


async def bookable_services(session: AsyncSession) -> list[Service]:
    """Active services that at least one active staff member offers."""
    offered = (
        select(staff_services.c.service_id)
        .join(Staff, Staff.id == staff_services.c.staff_id)
        .where(Staff.active)
    )
    query = select(Service).where(Service.active, Service.id.in_(offered)).order_by(Service.id)
    return list(await session.scalars(query))


async def staff_for_service(session: AsyncSession, service_id: int) -> list[Staff]:
    query = (
        select(Staff)
        .join(staff_services, staff_services.c.staff_id == Staff.id)
        .where(staff_services.c.service_id == service_id, Staff.active)
        .order_by(Staff.name)
    )
    return list(await session.scalars(query))


async def available_days(
    session: AsyncSession,
    settings: BusinessSettings,
    staff_id: int,
    service_id: int,
    now: datetime,
) -> list[date]:
    """Days within the booking horizon that still have a free slot."""
    today = now.astimezone(ZoneInfo(settings.business_timezone)).date()
    days = (today + timedelta(days=offset) for offset in range(settings.booking_horizon_days))
    return [
        day
        for day in days
        if await available_slots(session, settings, staff_id, service_id, day, now)
    ]


async def upcoming_bookings(
    session: AsyncSession, user_id: int, now: datetime
) -> list[tuple[Booking, Service, Staff]]:
    query = (
        select(Booking, Service, Staff)
        .join(Service, Service.id == Booking.service_id)
        .join(Staff, Staff.id == Booking.staff_id)
        .where(Booking.user_id == user_id, Booking.status == "confirmed", Booking.ends_at > now)
        .order_by(Booking.starts_at)
    )
    return [(row[0], row[1], row[2]) for row in await session.execute(query)]
