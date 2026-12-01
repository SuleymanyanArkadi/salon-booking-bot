"""Which bookings are due for a reminder."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Booking, Service, Staff


@dataclass(frozen=True)
class Reminder:
    booking_id: int
    user_id: int
    starts_at: datetime
    service: str
    staff: str


async def claim_due(session: AsyncSession, now: datetime, lead: timedelta) -> list[Reminder]:
    """Marks due reminders as sent and returns them, so each is handed out once.

    A booking made less than `lead` before the visit gets none: the client has
    only just chosen the time.
    """
    claimed = await session.scalars(
        update(Booking)
        .where(
            Booking.status == "confirmed",
            Booking.reminder_sent_at.is_(None),
            Booking.starts_at > now,
            Booking.starts_at <= now + lead,
            Booking.created_at <= Booking.starts_at - lead,
        )
        .values(reminder_sent_at=now)
        .returning(Booking.id)
    )
    rows = await session.execute(
        select(Booking.id, Booking.user_id, Booking.starts_at, Service.name, Staff.name)
        .join(Service, Service.id == Booking.service_id)
        .join(Staff, Staff.id == Booking.staff_id)
        .where(Booking.id.in_(claimed.all()))
        .order_by(Booking.starts_at)
    )
    return [Reminder(*row) for row in rows]


async def unclaim(session: AsyncSession, booking_id: int) -> None:
    """Puts a reminder back after a failed send, so it is tried again."""
    await session.execute(
        update(Booking).where(Booking.id == booking_id).values(reminder_sent_at=None)
    )
