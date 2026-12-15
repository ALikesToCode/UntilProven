import pytest
from datetime import date, datetime, timedelta
import weeks

def test_week_label_basic_date():
    assert weeks.week_label(date(2027, 1, 1)) == "2026-W53"
    assert weeks.week_label(date(2024, 12, 30)) == "2025-W01"
    assert weeks.week_label(date(2026, 1, 5)) == "2026-W02"

def test_week_label_datetime_input():
    dt = datetime(2027, 1, 1, 15, 30)
    assert weeks.week_label(dt) == "2026-W53"

def test_parse_week_basic_monday():
    assert weeks.parse_week("2026-W53") == date(2026, 12, 28)
    assert weeks.parse_week("2025-W01") == date(2024, 12, 30)

def test_parse_week_with_day_suffix_1_to_7():
    assert weeks.parse_week("2026-W53-1") == date(2026, 12, 28)  # Monday
    assert weeks.parse_week("2026-W53-7") == date(2027, 1, 3)    # Sunday

def test_parse_week_lowercase_w():
    assert weeks.parse_week("2026-w53") == date(2026, 12, 28)
    assert weeks.parse_week("2026-w53-7") == date(2027, 1, 3)

def test_parse_week_invalid_week_00():
    with pytest.raises(ValueError):
        weeks.parse_week("2026-W00")

def test_parse_week_invalid_week_53_for_52_week_year():
    # 2025 has only 52 weeks, so W53 is invalid
    with pytest.raises(ValueError):
        weeks.parse_week("2025-W53")

def test_parse_week_invalid_day_below_1():
    with pytest.raises(ValueError):
        weeks.parse_week("2026-W53-0")

def test_parse_week_invalid_day_above_7():
    with pytest.raises(ValueError):
        weeks.parse_week("2026-W53-8")

def test_parse_week_invalid_week_one_digit():
    with pytest.raises(ValueError):
        weeks.parse_week("2026-W5")

def test_parse_week_invalid_missing_dash_after_year():
    with pytest.raises(ValueError):
        weeks.parse_week("2026W53")

def test_parse_week_invalid_text():
    with pytest.raises(ValueError):
        weeks.parse_week("not-a-week-label")

def test_parse_week_invalid_extra_text():
    with pytest.raises(ValueError):
        weeks.parse_week("2026-W53-extra")

def test_parse_week_valid_week_52():
    # 2025-W52 is valid and should return correct Monday
    monday = weeks.parse_week("2025-W52")
    assert monday.weekday() == 0
    assert monday.isocalendar()[0] == 2025
    assert monday.isocalendar()[1] == 52

def test_parse_week_valid_week_1():
    monday = weeks.parse_week("2026-W01")
    assert monday.weekday() == 0
    assert monday.isocalendar()[1] == 1

def test_week_label_for_year_with_52_weeks():
    # 2025-12-29 is Monday of week 52 in 2025
    assert weeks.week_label(date(2025, 12, 29)) == "2025-W52"

def test_week_label_for_year_starting_with_week_1():
    # 2025-12-30 is Tuesday, week 1 of 2026
    assert weeks.week_label(date(2025, 12, 30)) == "2026-W01"

def test_parse_week_day_suffix_strips_whitespace():
    assert weeks.parse_week(" 2026-W53-7 ") == date(2027, 1, 3)

def test_parse_week_day_suffix_invalid_non_digit():
    with pytest.raises(ValueError):
        weeks.parse_week("2026-W53-x")
