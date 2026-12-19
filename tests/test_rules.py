import datetime as dt

from app.domain.rules import upcoming_dates

MONDAY_NOON = dt.datetime(2026, 1, 5, 12, 0)


def test_one_date_per_weekday_in_the_window():
    assert upcoming_dates(2, dt.time(17), MONDAY_NOON) == [dt.date(2026, 1, 7)]
    assert upcoming_dates(6, dt.time(17), MONDAY_NOON) == [dt.date(2026, 1, 11)]


def test_today_counts_only_until_the_session_ends():
    assert upcoming_dates(0, dt.time(13), MONDAY_NOON) == [dt.date(2026, 1, 5)]
    assert upcoming_dates(0, dt.time(11), MONDAY_NOON) == []
