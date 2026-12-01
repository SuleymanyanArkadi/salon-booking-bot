from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.services.slots import free_slots

YEREVAN = ZoneInfo("Asia/Yerevan")  # UTC+4
DAY = date(2027, 3, 1)
LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(DAY, time(hour, minute), YEREVAN)


def slots(working, busy=(), duration=HOUR, step=HOUR, now=LONG_AGO, zone=YEREVAN, day=DAY):
    found = free_slots(day, zone, working, busy, duration, step, now)
    return [s.astimezone(zone).strftime("%H:%M") for s in found]


def test_service_must_end_by_closing_time():
    assert slots([(time(10), time(13))], duration=timedelta(minutes=90), step=HOUR) == [
        "10:00",
        "11:00",
    ]


def test_returns_utc():
    first = free_slots(DAY, YEREVAN, [(time(10), time(11))], [], HOUR, HOUR, LONG_AGO)[0]
    assert first == datetime(2027, 3, 1, 6, tzinfo=UTC)
    assert first.tzinfo == UTC


def test_busy_time_is_excluded_but_touching_it_is_fine():
    assert slots([(time(10), time(14))], busy=[(at(11), at(12))]) == ["10:00", "12:00", "13:00"]


def test_partial_overlap_blocks_the_slot():
    assert slots([(time(10), time(13))], busy=[(at(10, 30), at(11, 15))]) == ["12:00"]


def test_past_slots_are_hidden():
    assert slots([(time(10), time(13))], now=at(11)) == ["12:00"]


def test_lunch_break_cannot_be_spanned():
    working = [(time(14), time(15)), (time(10), time(11))]
    assert slots(working, duration=timedelta(minutes=60)) == ["10:00", "14:00"]
    assert slots(working, duration=timedelta(minutes=90)) == []


def test_daylight_saving_change_skips_the_missing_hour():
    # Berlin jumps from 02:00 to 03:00 on 2027-03-28.
    found = slots([(time(1), time(4))], zone=ZoneInfo("Europe/Berlin"), day=date(2027, 3, 28))
    assert found == ["01:00", "03:00"]
