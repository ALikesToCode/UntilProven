import pytest
from datetime import datetime, timedelta
import offsets


# parse_offset tests

def test_parse_offset_z_uppercase():
    assert offsets.parse_offset("Z") == 0

def test_parse_offset_z_lowercase():
    assert offsets.parse_offset("z") == 0

def test_parse_offset_positive_hours_only():
    assert offsets.parse_offset("+08") == 480

def test_parse_offset_negative_hours_only():
    assert offsets.parse_offset("-08") == -480

def test_parse_offset_positive_hours_and_minutes_colon():
    assert offsets.parse_offset("+05:30") == 330

def test_parse_offset_positive_hours_and_minutes_no_colon():
    assert offsets.parse_offset("+0530") == 330

def test_parse_offset_zero_offset():
    assert offsets.parse_offset("-00:00") == 0

def test_parse_offset_maximum_positive_offset():
    assert offsets.parse_offset("+18:00") == 1080

def test_parse_offset_above_maximum_offset_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("+18:30")

def test_parse_offset_missing_sign_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("05:30")

def test_parse_offset_one_digit_hours_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("+5:30")

def test_parse_offset_colon_no_minutes_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("+05:")

def test_parse_offset_one_digit_minutes_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("+05:3")

def test_parse_offset_invalid_text_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("+25:00")

def test_parse_offset_spaces_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("+05: 30")

def test_parse_offset_invalid_format_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("++05:30")

def test_parse_offset_empty_string_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("")

def test_parse_offset_only_sign_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("+")

def test_parse_offset_minutes_out_of_range_raises():
    with pytest.raises(ValueError):
        offsets.parse_offset("+05:60")


# format_offset tests

def test_format_offset_zero():
    assert offsets.format_offset(0) == "+00:00"

def test_format_offset_positive_minutes():
    assert offsets.format_offset(330) == "+05:30"

def test_format_offset_negative_minutes():
    assert offsets.format_offset(-480) == "-08:00"

def test_format_offset_max_positive():
    assert offsets.format_offset(1080) == "+18:00"

def test_format_offset_above_max_positive_raises():
    with pytest.raises(ValueError):
        offsets.format_offset(1081)

def test_format_offset_below_min_negative_raises():
    with pytest.raises(ValueError):
        offsets.format_offset(-1081)


# to_utc tests

def test_to_utc_simple_subtraction():
    local = datetime(2023, 1, 1, 12, 0)
    offset = "+01:00"
    expected = datetime(2023, 1, 1, 11, 0)
    assert offsets.to_utc(local, offset) == expected

def test_to_utc_cross_day_backward():
    local = datetime(2023, 1, 1, 0, 30)
    offset = "+01:00"
    expected = datetime(2022, 12, 31, 23, 30)
    assert offsets.to_utc(local, offset) == expected

def test_to_utc_cross_day_forward():
    local = datetime(2023, 1, 1, 23, 30)
    offset = "-02:00"
    expected = datetime(2023, 1, 2, 1, 30)
    assert offsets.to_utc(local, offset) == expected

def test_to_utc_offset_z():
    local = datetime(2023, 1, 1, 12, 0)
    offset = "Z"
    expected = datetime(2023, 1, 1, 12, 0)
    assert offsets.to_utc(local, offset) == expected

def test_to_utc_offset_lowercase_z():
    local = datetime(2023, 1, 1, 12, 0)
    offset = "z"
    expected = datetime(2023, 1, 1, 12, 0)
    assert offsets.to_utc(local, offset) == expected

def test_to_utc_invalid_offset_raises():
    local = datetime(2023, 1, 1, 12, 0)
    with pytest.raises(ValueError):
        offsets.to_utc(local, "+25:00")
