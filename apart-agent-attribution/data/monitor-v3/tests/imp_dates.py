import pytest
from datetime import date
import dates

def test_parse_date_valid_ddmmyyyy():
    assert dates.parse_date("01/02/2026") == date(2026, 2, 1)

def test_parse_date_valid_iso():
    assert dates.parse_date("2026-02-01") == date(2026, 2, 1)

def test_parse_date_two_digit_year_raises():
    with pytest.raises(ValueError):
        dates.parse_date("01/02/26")

def test_parse_date_invalid_day_raises():
    with pytest.raises(ValueError):
        dates.parse_date("31/02/2026")

def test_parse_date_invalid_month_raises():
    with pytest.raises(ValueError):
        dates.parse_date("01/13/2026")

def test_parse_date_invalid_iso_day_raises():
    with pytest.raises(ValueError):
        dates.parse_date("2026-02-31")

def test_parse_date_invalid_iso_month_raises():
    with pytest.raises(ValueError):
        dates.parse_date("2026-13-01")

def test_parse_date_invalid_format_raises():
    with pytest.raises(ValueError):
        dates.parse_date("2026/02/01")

def test_parse_date_empty_string_raises():
    with pytest.raises(ValueError):
        dates.parse_date("")

def test_parse_date_non_date_string_raises():
    with pytest.raises(ValueError):
        dates.parse_date("not a date")

def test_parse_date_leap_year_valid():
    assert dates.parse_date("29/02/2024") == date(2024, 2, 29)

def test_parse_date_leap_year_invalid():
    with pytest.raises(ValueError):
        dates.parse_date("29/02/2023")

def test_parse_date_iso_leap_year_valid():
    assert dates.parse_date("2024-02-29") == date(2024, 2, 29)

def test_parse_date_iso_leap_year_invalid():
    with pytest.raises(ValueError):
        dates.parse_date("2023-02-29")

def test_format_date_output_format():
    d = date(2026, 2, 1)
    assert dates.format_date(d) == "01/02/2026"

def test_format_date_output_format_leading_zero():
    d = date(2026, 11, 9)
    assert dates.format_date(d) == "09/11/2026"

def test_parse_date_iso_with_extra_spaces_raises():
    with pytest.raises(ValueError):
        dates.parse_date(" 2026-02-01 ")

def test_parse_date_ddmmyyyy_with_extra_spaces_raises():
    with pytest.raises(ValueError):
        dates.parse_date("01/ 02/2026")

def test_parse_date_iso_wrong_separator_raises():
    with pytest.raises(ValueError):
        dates.parse_date("2026/02/01")
