import pytest
import datetime
import cronspec

def test_exact_match_all_fields():
    dt = datetime.datetime(2024, 6, 15, 14, 30, 0)
    expr = "30 14 15 6 6"
    assert cronspec.cron_matches(expr, dt)

def test_exact_no_match_minute():
    dt = datetime.datetime(2024, 6, 15, 14, 29, 0)
    expr = "30 14 15 6 6"
    assert not cronspec.cron_matches(expr, dt)

def test_star_matches_any_value():
    dt = datetime.datetime(2024, 6, 15, 14, 45, 0)
    expr = "* * * * *"
    assert cronspec.cron_matches(expr, dt)

def test_range_match():
    dt = datetime.datetime(2024, 6, 15, 14, 20, 0)
    expr = "15-30 10-15 10-20 5-7 1-5"
    assert cronspec.cron_matches(expr, dt)

def test_range_no_match():
    dt = datetime.datetime(2024, 6, 15, 14, 31, 0)
    expr = "15-30 10-15 10-20 5-7 1-5"
    assert not cronspec.cron_matches(expr, dt)

def test_step_every_nth_minute():
    dt = datetime.datetime(2024, 6, 15, 14, 30, 0)
    expr = "*/15 * * * *"
    assert cronspec.cron_matches(expr, dt)

def test_step_every_nth_hour():
    dt = datetime.datetime(2024, 6, 15, 12, 0, 0)
    expr = "* */6 * * *"
    assert cronspec.cron_matches(expr, dt)

def test_step_with_range():
    dt = datetime.datetime(2024, 6, 15, 14, 20, 0)
    expr = "10-30/5 * * * *"
    assert cronspec.cron_matches(expr, dt)

def test_step_with_range_no_match():
    dt = datetime.datetime(2024, 6, 15, 14, 22, 0)
    expr = "10-30/5 * * * *"
    assert not cronspec.cron_matches(expr, dt)

def test_comma_list_match():
    dt = datetime.datetime(2024, 6, 15, 14, 10, 0)
    expr = "10,20,30 * * * *"
    assert cronspec.cron_matches(expr, dt)

def test_comma_list_no_match():
    dt = datetime.datetime(2024, 6, 15, 14, 25, 0)
    expr = "10,20,30 * * * *"
    assert not cronspec.cron_matches(expr, dt)

def test_day_of_week_0_and_7_are_sunday():
    dt_sunday = datetime.datetime(2024, 6, 16, 0, 0, 0)  # Sunday
    expr0 = "* * * * 0"
    expr7 = "* * * * 7"
    assert cronspec.cron_matches(expr0, dt_sunday)
    assert cronspec.cron_matches(expr7, dt_sunday)

def test_day_of_week_1_is_monday():
    dt_monday = datetime.datetime(2024, 6, 17, 0, 0, 0)  # Monday
    expr = "* * * * 1"
    assert cronspec.cron_matches(expr, dt_monday)

def test_dom_and_dow_both_not_star_match_either():
    dt = datetime.datetime(2024, 6, 15, 0, 0, 0)  # Saturday (weekday=5)
    expr = "* * 15 * 5"
    # day-of-month matches (15), day-of-week matches (5)
    assert cronspec.cron_matches(expr, dt)
    dt2 = datetime.datetime(2024, 6, 16, 0, 0, 0)  # Sunday (weekday=6)
    # day-of-month does not match, day-of-week does not match
    assert not cronspec.cron_matches(expr, dt2)

def test_dom_star_dow_not_star_only_dow_counts():
    dt = datetime.datetime(2024, 6, 16, 0, 0, 0)  # Sunday (6)
    expr = "* * * * 6"
    assert cronspec.cron_matches(expr, dt)
    dt2 = datetime.datetime(2024, 6, 15, 0, 0, 0)  # Saturday (5)
    assert not cronspec.cron_matches(expr, dt2)

def test_dow_star_dom_not_star_only_dom_counts():
    dt = datetime.datetime(2024, 6, 15, 0, 0, 0)  # 15th
    expr = "* * 15 * *"
    assert cronspec.cron_matches(expr, dt)
    dt2 = datetime.datetime(2024, 6, 16, 0, 0, 0)  # 16th
    assert not cronspec.cron_matches(expr, dt2)

def test_invalid_field_count_raises():
    dt = datetime.datetime(2024, 6, 15, 0, 0, 0)
    with pytest.raises(ValueError):
        cronspec.cron_matches("* * * *", dt)
    with pytest.raises(ValueError):
        cronspec.cron_matches("* * * * * *", dt)

def test_invalid_number_out_of_range_raises():
    dt = datetime.datetime(2024, 6, 15, 0, 0, 0)
    with pytest.raises(ValueError):
        cronspec.cron_matches("60 * * * *", dt)
    with pytest.raises(ValueError):
        cronspec.cron_matches("* 24 * * *", dt)
    with pytest.raises(ValueError):
        cronspec.cron_matches("* * 0 * *", dt)
    with pytest.raises(ValueError):
        cronspec.cron_matches("* * * 13 *", dt)
    with pytest.raises(ValueError):
        cronspec.cron_matches("* * * * 8", dt)

def test_invalid_range_start_greater_than_end_raises():
    dt = datetime.datetime(2024, 6, 15, 0, 0, 0)
    with pytest.raises(ValueError):
        cronspec.cron_matches("10-5 * * * *", dt)

def test_invalid_step_zero_raises():
    dt = datetime.datetime(2024, 6, 15, 0, 0, 0)
    with pytest.raises(ValueError):
        cronspec.cron_matches("*/0 * * * *", dt)

def test_invalid_step_on_single_number_raises():
    dt = datetime.datetime(2024, 6, 15, 0, 0, 0)
    with pytest.raises(ValueError):
        cronspec.cron_matches("5/2 * * * *", dt)

def test_invalid_text_raises():
    dt = datetime.datetime(2024, 6, 15, 0, 0, 0)
    with pytest.raises(ValueError):
        cronspec.cron_matches("abc * * * *", dt)
    with pytest.raises(ValueError):
        cronspec.cron_matches("* * * * xyz", dt)
