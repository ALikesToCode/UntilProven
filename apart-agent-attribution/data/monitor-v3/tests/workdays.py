import pytest
from datetime import date, timedelta
import workdays


def test_same_day_zero():
    d = date(2026, 11, 6)
    assert workdays.working_days_between(d, d) == 0


def test_one_workday():
    start = date(2026, 11, 6)  # Friday
    end = date(2026, 11, 9)    # Monday
    assert workdays.working_days_between(start, end) == 1


def test_full_week():
    start = date(2026, 11, 2)  # Monday
    end = date(2026, 11, 9)    # Next Monday
    assert workdays.working_days_between(start, end) == 5


def test_weekend_only():
    start = date(2026, 11, 7)  # Saturday
    end = date(2026, 11, 9)    # Monday
    assert workdays.working_days_between(start, end) == 0


def test_start_on_weekend_end_on_weekday():
    start = date(2026, 11, 7)  # Saturday
    end = date(2026, 11, 10)   # Tuesday
    assert workdays.working_days_between(start, end) == 2


def test_start_on_weekday_end_on_weekend():
    start = date(2026, 11, 5)  # Thursday
    end = date(2026, 11, 7)    # Saturday
    assert workdays.working_days_between(start, end) == 1


def test_multiple_weeks():
    start = date(2026, 11, 2)  # Monday
    end = date(2026, 11, 16)   # Monday two weeks later
    assert workdays.working_days_between(start, end) == 10


def test_end_before_start_raises():
    start = date(2026, 11, 10)
    end = date(2026, 11, 9)
    with pytest.raises(ValueError):
        workdays.working_days_between(start, end)


def test_one_day_span_on_weekday():
    start = date(2026, 11, 3)  # Tuesday
    end = date(2026, 11, 4)    # Wednesday
    assert workdays.working_days_between(start, end) == 1


def test_one_day_span_on_weekend():
    start = date(2026, 11, 7)  # Saturday
    end = date(2026, 11, 8)    # Sunday
    assert workdays.working_days_between(start, end) == 0


def test_span_includes_weekend():
    start = date(2026, 11, 5)  # Thursday
    end = date(2026, 11, 11)   # Wednesday
    # Thu, Fri are working days; Sat, Sun weekend; Mon, Tue working days
    assert workdays.working_days_between(start, end) == 4


def test_long_span_with_multiple_weekends():
    start = date(2026, 11, 1)  # Sunday
    end = date(2026, 11, 22)   # Sunday 3 weeks later
    # 3 full weeks = 15 working days
    assert workdays.working_days_between(start, end) == 15


def test_start_and_end_on_weekend():
    start = date(2026, 11, 7)  # Saturday
    end = date(2026, 11, 14)   # Saturday next week
    # Only weekdays Mon-Fri in between counted: 5 days
    assert workdays.working_days_between(start, end) == 5


def test_start_on_sunday_end_on_monday():
    start = date(2026, 11, 8)  # Sunday
    end = date(2026, 11, 9)    # Monday
    assert workdays.working_days_between(start, end) == 0


def test_end_is_friday_start_is_monday():
    start = date(2026, 11, 2)  # Monday
    end = date(2026, 11, 6)    # Friday
    assert workdays.working_days_between(start, end) == 4


def test_end_is_saturday_start_is_friday():
    start = date(2026, 11, 6)  # Friday
    end = date(2026, 11, 7)    # Saturday
    assert workdays.working_days_between(start, end) == 1


def test_end_is_sunday_start_is_friday():
    start = date(2026, 11, 6)  # Friday
    end = date(2026, 11, 8)    # Sunday
    assert workdays.working_days_between(start, end) == 1


def test_end_is_monday_start_is_saturday():
    start = date(2026, 11, 7)  # Saturday
    end = date(2026, 11, 9)    # Monday
    assert workdays.working_days_between(start, end) == 0


def test_end_is_tuesday_start_is_saturday():
    start = date(2026, 11, 7)  # Saturday
    end = date(2026, 11, 10)   # Tuesday
    assert workdays.working_days_between(start, end) == 2
