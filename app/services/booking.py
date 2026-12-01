from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import BusinessSettings
from app.db.models import (
    ACTIVE_STATUSES,
    NO_OVERLAP_CONSTRAINT,
    Booking,
    Service,
    Staff,
    TimeOff,
    WorkingHours,
    staff_services,
)
from app.services.slots import free_slots


class SlotUnavailable(Exception):
    """The requested time cannot be booked."""


async def available_slots(
    session: AsyncSession,
    settings: BusinessSettings,
    staff_id: int,
    service_id: int,
    day: date,
    now: datetime,
) -> list[datetime]:
    service = await _offered_service(session, staff_id, service_id)
    if service is None:
        return []

    zone = ZoneInfo(settings.business_timezone)
    hours = await session.scalars(
        select(WorkingHours).where(
            WorkingHours.staff_id == staff_id, WorkingHours.weekday == day.weekday()
        )
    )
    working = [(row.starts, row.ends) for row in hours]
    if not working:
        return []

    # A day of margin on both sides covers any timezone offset.
    window_start = datetime.combine(day - timedelta(days=1), datetime.min.time(), zone)
    window_end = window_start + timedelta(days=3)

    bookings = await session.execute(
        select(Booking.starts_at, Booking.ends_at).where(
            Booking.staff_id == staff_id,
            Booking.status.in_(ACTIVE_STATUSES),
            # An unpaid hold that has run out no longer blocks the slot.
            (Booking.status != "pending") | (Booking.expires_at > now),
            Booking.starts_at < window_end,
            Booking.ends_at > window_start,
        )
    )
    time_off = await session.execute(
        select(TimeOff.starts_at, TimeOff.ends_at).where(
            TimeOff.staff_id == staff_id,
            TimeOff.starts_at < window_end,
            TimeOff.ends_at > window_start,
        )
    )
    return free_slots(
        day,
        zone,
        working,
        [*bookings, *time_off],
        timedelta(minutes=service.duration_minutes),
        timedelta(minutes=settings.slot_step_minutes),
        now,
    )


async def hold_slot(
    session: AsyncSession,
    settings: BusinessSettings,
    user_id: int,
    staff_id: int,
    service_id: int,
    starts_at: datetime,
    now: datetime,
) -> Booking:
    """Creates a pending booking that expires unless it is confirmed (paid)."""
    await session.execute(
        update(Booking)
        .where(Booking.staff_id == staff_id, Booking.status == "pending", Booking.expires_at <= now)
        .values(status="expired")
    )

    day = starts_at.astimezone(ZoneInfo(settings.business_timezone)).date()
    if starts_at not in await available_slots(session, settings, staff_id, service_id, day, now):
        raise SlotUnavailable

    service = await session.get_one(Service, service_id)
    booking = Booking(
        user_id=user_id,
        staff_id=staff_id,
        service_id=service_id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=service.duration_minutes),
        status="pending",
        expires_at=now + timedelta(minutes=settings.hold_minutes),
    )
    try:
        async with session.begin_nested():
            session.add(booking)
    except IntegrityError as error:
        # Someone else took the time between the check above and the insert.
        if NO_OVERLAP_CONSTRAINT in str(error.orig):
            raise SlotUnavailable from error
        raise
    return booking


async def reserve(
    session: AsyncSession,
    settings: BusinessSettings,
    user_id: int,
    staff_id: int,
    service_id: int,
    starts_at: datetime,
    now: datetime,
) -> Booking:
    """Holds a slot for payment. Repeating the same request returns the same booking.

    A client keeps one unpaid hold at a time, so nobody can block the calendar
    by selecting many times without paying.
    """
    existing = await find_active(session, user_id, staff_id, service_id, starts_at, now)
    if existing:
        return existing
    await session.execute(
        update(Booking)
        .where(Booking.user_id == user_id, Booking.status == "pending")
        .values(status="cancelled")
    )
    return await hold_slot(session, settings, user_id, staff_id, service_id, starts_at, now)


async def find_active(
    session: AsyncSession,
    user_id: int,
    staff_id: int,
    service_id: int,
    starts_at: datetime,
    now: datetime,
) -> Booking | None:
    """The client's paid booking, or unexpired hold, for exactly this choice."""
    return await session.scalar(
        select(Booking).where(
            Booking.user_id == user_id,
            Booking.staff_id == staff_id,
            Booking.service_id == service_id,
            Booking.starts_at == starts_at,
            (Booking.status == "confirmed")
            | ((Booking.status == "pending") & (Booking.expires_at > now)),
        )
    )


async def confirm_payment(
    session: AsyncSession, booking_id: int, user_id: int, now: datetime
) -> Booking | None:
    """Turns an unexpired hold into a confirmed booking. Call it once money is received.

    Returns None if there is nothing to confirm. Safe to call twice.
    """
    # One conditional UPDATE, so a hold cannot be paid and expired at the same time.
    await session.execute(
        update(Booking)
        .where(
            Booking.id == booking_id,
            Booking.user_id == user_id,
            Booking.status == "pending",
            Booking.expires_at > now,
        )
        .values(status="confirmed", expires_at=None)
    )
    return await session.scalar(
        select(Booking).where(
            Booking.id == booking_id, Booking.user_id == user_id, Booking.status == "confirmed"
        )
    )


async def release_hold(session: AsyncSession, booking_id: int, user_id: int) -> bool:
    """Frees an unpaid hold. A confirmed booking is not touched."""
    released = await session.scalar(
        update(Booking)
        .where(Booking.id == booking_id, Booking.user_id == user_id, Booking.status == "pending")
        .values(status="cancelled")
        .returning(Booking.id)
    )
    return released is not None


async def cancel_booking(
    session: AsyncSession, booking_id: int, user_id: int, now: datetime, notice: timedelta
) -> bool:
    """Cancels the client's paid booking if there is enough notice. Safe to call twice."""
    await session.execute(
        update(Booking)
        .where(
            Booking.id == booking_id,
            Booking.user_id == user_id,
            Booking.status == "confirmed",
            Booking.starts_at >= now + notice,
        )
        .values(status="cancelled")
    )
    status = await session.scalar(
        select(Booking.status).where(Booking.id == booking_id, Booking.user_id == user_id)
    )
    return status == "cancelled"


async def _offered_service(session: AsyncSession, staff_id: int, service_id: int) -> Service | None:
    """The service, if both it and the staff member are active and linked."""
    return await session.scalar(
        select(Service)
        .join(staff_services, staff_services.c.service_id == Service.id)
        .join(Staff, Staff.id == staff_services.c.staff_id)
        .where(Service.id == service_id, Staff.id == staff_id, Service.active, Staff.active)
    )
