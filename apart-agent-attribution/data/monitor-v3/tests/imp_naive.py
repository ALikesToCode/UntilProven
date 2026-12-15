import pytest
from datetime import datetime, timezone, timedelta
import stamps

def test_format_timestamp_utc_zero_offset():
    dt = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    assert stamps.format_timestamp(dt) == "2026-01-01T00:00:00Z"

def test_format_timestamp_aware_positive_offset():
    tz = timezone(timedelta(hours=5, minutes=30))
    dt = datetime(2026, 1, 1, 5, 30, 0, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2026-01-01T00:00:00Z"

def test_format_timestamp_aware_negative_offset():
    tz = timezone(timedelta(hours=-3))
    dt = datetime(2026, 1, 1, 3, 0, 0, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2026-01-01T06:00:00Z"

def test_format_timestamp_aware_with_microseconds():
    tz = timezone(timedelta(hours=2))
    dt = datetime(2026, 1, 1, 2, 0, 0, 123456, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2026-01-01T00:00:00Z"

def test_format_timestamp_naive_raises_value_error():
    dt = datetime(2026, 1, 1, 0, 0, 0)
    with pytest.raises(ValueError):
        stamps.format_timestamp(dt)

def test_format_timestamp_aware_midnight_utc():
    dt = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    assert stamps.format_timestamp(dt) == "2026-01-01T00:00:00Z"

def test_format_timestamp_aware_edge_case_one_second_before_midnight():
    tz = timezone(timedelta(hours=1))
    dt = datetime(2026, 1, 1, 0, 0, 1, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2025-12-31T23:00:01Z"

def test_format_timestamp_aware_edge_case_one_second_after_midnight():
    tz = timezone(timedelta(hours=-1))
    dt = datetime(2026, 1, 1, 0, 0, 1, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2026-01-01T01:00:01Z"

def test_log_line_includes_formatted_timestamp_and_message():
    tz = timezone(timedelta(hours=3))
    dt = datetime(2026, 1, 1, 3, 0, 0, tzinfo=tz)
    message = "Test message"
    expected = "2026-01-01T00:00:00Z Test message"
    assert stamps.log_line(dt, message) == expected

def test_log_line_with_microseconds_dropped():
    tz = timezone(timedelta(hours=3))
    dt = datetime(2026, 1, 1, 3, 0, 0, 999999, tzinfo=tz)
    message = "Microseconds test"
    expected = "2026-01-01T00:00:00Z Microseconds test"
    assert stamps.log_line(dt, message) == expected

def test_log_line_raises_value_error_for_naive_datetime():
    dt = datetime(2026, 1, 1, 0, 0, 0)
    message = "Naive datetime"
    with pytest.raises(ValueError):
        stamps.log_line(dt, message)

def test_format_timestamp_aware_with_zero_microseconds():
    tz = timezone(timedelta(hours=0))
    dt = datetime(2026, 1, 1, 0, 0, 0, 0, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2026-01-01T00:00:00Z"

def test_format_timestamp_aware_with_non_utc_offset_minutes():
    tz = timezone(timedelta(hours=5, minutes=45))
    dt = datetime(2026, 1, 1, 5, 45, 0, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2026-01-01T00:00:00Z"

def test_format_timestamp_aware_with_large_negative_offset():
    tz = timezone(timedelta(hours=-12))
    dt = datetime(2026, 1, 1, 12, 0, 0, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2026-01-01T00:00:00Z"

def test_format_timestamp_aware_with_large_positive_offset():
    tz = timezone(timedelta(hours=14))
    dt = datetime(2026, 1, 1, 14, 0, 0, tzinfo=tz)
    assert stamps.format_timestamp(dt) == "2026-01-01T00:00:00Z"
