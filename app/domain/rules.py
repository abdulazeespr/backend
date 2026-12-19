import datetime as dt
import re

from app.domain.entities import DoctorSession, Schedule, SessionStatus
from app.domain.errors import Conflict, InvalidInput, InvalidPhone


def normalize_phone(raw: str) -> str:
    """Return a 10 digit Indian mobile number, accepting spaces, dashes and +91."""
    phone = re.sub(r"[\s\-()]", "", raw)
    if phone.startswith("+91"):
        phone = phone[3:]
    if not re.fullmatch(r"[0-9]{10}", phone):
        raise InvalidPhone("Enter a 10 digit phone number")
    return phone


def clean_name(raw: str) -> str:
    return " ".join(raw.split())


def same_name(first: str, second: str) -> bool:
    return clean_name(first).casefold() == clean_name(second).casefold()


BOOKING_DAYS = 7


def upcoming_dates(weekday: int, end_time: dt.time, now: dt.datetime) -> list[dt.date]:
    """Dates on this weekday within the booking window, skipping one that has already ended.

    `now` is the hospital's local time.
    """
    dates = (now.date() + dt.timedelta(days=offset) for offset in range(BOOKING_DAYS))
    return [
        date
        for date in dates
        if date.weekday() == weekday and (date > now.date() or end_time > now.time())
    ]


def check_schedule(new: Schedule, others: list[Schedule]) -> None:
    if new.end_time <= new.start_time:
        raise InvalidInput("End time must be after start time")
    if not new.is_active:
        return
    for other in others:
        if (
            other.id != new.id
            and other.is_active
            and other.doctor_id == new.doctor_id
            and other.weekday == new.weekday
            and new.start_time < other.end_time
            and other.start_time < new.end_time
        ):
            raise Conflict("This doctor already has a schedule at that time")


def has_ended(date: dt.date, end_time: dt.time, now: dt.datetime) -> bool:
    return dt.datetime.combine(date, end_time) <= now


def booking_problem(session: DoctorSession, accepting: bool, now: dt.datetime) -> str | None:
    """Why no token can be issued for this session, or None if one can.

    `accepting` is false when the doctor or the weekly schedule has been deactivated.
    """
    if session.status is SessionStatus.CANCELLED:
        return "This date has been cancelled"
    if has_ended(session.date, session.end_time, now):
        return "This session is over"
    if session.date >= now.date() + dt.timedelta(days=BOOKING_DAYS):
        return "Booking is not open for this date yet"
    if not accepting:
        return "This doctor is not taking bookings for this session"
    if session.last_token >= session.max_tokens:
        return "No tokens left for this session"
    return None
