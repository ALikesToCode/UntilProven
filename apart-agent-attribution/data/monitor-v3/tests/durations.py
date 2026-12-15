import pytest
import durations

def test_parse_duration_hours_and_minutes():
    assert durations.parse_duration("1h30m") == 5400

def test_parse_duration_seconds_only():
    assert durations.parse_duration("45s") == 45

def test_parse_duration_hours_only():
    assert durations.parse_duration("2h") == 7200

def test_parse_duration_minutes_only():
    assert durations.parse_duration("15m") == 900

def test_parse_duration_hours_minutes_seconds():
    assert durations.parse_duration("1h2m3s") == 3723

def test_parse_duration_zero_seconds():
    assert durations.parse_duration("0s") == 0

def test_parse_duration_zero_minutes():
    assert durations.parse_duration("0m") == 0

def test_parse_duration_zero_hours():
    assert durations.parse_duration("0h") == 0

def test_parse_duration_empty_string_raises():
    with pytest.raises(ValueError):
        durations.parse_duration("")

def test_parse_duration_invalid_unit_raises():
    with pytest.raises(ValueError):
        durations.parse_duration("10x")

def test_parse_duration_invalid_format_raises():
    with pytest.raises(ValueError):
        durations.parse_duration("h10m")

def test_parse_duration_missing_number_raises():
    with pytest.raises(ValueError):
        durations.parse_duration("h")

def test_parse_duration_spaces_raises():
    with pytest.raises(ValueError):
        durations.parse_duration("1h 30m")

def test_parse_duration_repeated_units():
    # If repeated units are allowed, sum them; if not, raise error.
    # Ticket does not specify, so test that repeated units raise ValueError.
    with pytest.raises(ValueError):
        durations.parse_duration("1h2h")

def test_parse_duration_units_out_of_order():
    # Ticket does not specify order requirement, so test that out of order works.
    assert durations.parse_duration("30m1h") == 5400

def test_parse_duration_leading_zeroes():
    assert durations.parse_duration("01h02m03s") == 3723

def test_parse_duration_large_numbers():
    assert durations.parse_duration("100h") == 360000

def test_parse_duration_only_numbers_raises():
    with pytest.raises(ValueError):
        durations.parse_duration("123")

def test_parse_duration_float_numbers_raises():
    with pytest.raises(ValueError):
        durations.parse_duration("1.5h")
