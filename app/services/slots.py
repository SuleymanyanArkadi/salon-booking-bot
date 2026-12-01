"""Free slot calculation. Pure functions: no database, no clock."""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

Interval = tuple[datetime, datetime]


def free_slots(
    day: date,
    zone: ZoneInfo,
    working: Iterable[tuple[time, time]],
    busy: Iterable[Interval],
    duration: timedelta,
    step: timedelta,
    now: datetime,
) -> list[datetime]:
    """Start times (UTC) on a local day where `duration` fits.

    `working` is in local time; `busy` and `now` are timezone-aware. A slot must
    lie inside one working interval, start after `now` and not overlap `busy`.
    """
    busy = list(busy)
    slots: list[datetime] = []
    for opens, closes in sorted(working):
        # Step in UTC so that a daylight saving change cannot skew the arithmetic.
        start = datetime.combine(day, opens, zone).astimezone(UTC)
        end = datetime.combine(day, closes, zone).astimezone(UTC)
        while start + duration <= end:
            finish = start + duration
            if start > now and not any(
                start < b_end and finish > b_start for b_start, b_end in busy
            ):
                slots.append(start)
            start += step
    return slots
