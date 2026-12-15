import pytest
import clock

def test_parse_time_24_hour_valid():
    assert clock.parse_time("0:00") == 0
    assert clock.parse_time("00:00") == 0
    assert clock.parse_time("23:59") == 23*60 + 59
    assert clock.parse_time("7:05") == 7*60 + 5
    assert clock.parse_time("12:30") == 12*60 + 30

def test_parse_time_24_hour_invalid_hour():
    with pytest.raises(ValueError):
        clock.parse_time("24:00")
    with pytest.raises(ValueError):
        clock.parse_time("25:00")
    with pytest.raises(ValueError):
        clock.parse_time("-1:00")

def test_parse_time_24_hour_invalid_minute():
    with pytest.raises(ValueError):
        clock.parse_time("12:60")
    with pytest.raises(ValueError):
        clock.parse_time("12:6")
    with pytest.raises(ValueError):
        clock.parse_time("12:6a")

def test_parse_time_24_hour_with_seconds_valid():
    assert clock.parse_time("0:00:00") == 0
    assert clock.parse_time("23:59:59") == 23*60 + 59
    assert clock.parse_time("7:05:30") == 7*60 + 5

def test_parse_time_12_hour_valid_am_pm():
    assert clock.parse_time("12 am") == 0
    assert clock.parse_time("12:00 am") == 0
    assert clock.parse_time("12:30 am") == 30
    assert clock.parse_time("12 pm") == 12*60
    assert clock.parse_time("12:30 pm") == 12*60 + 30
    assert clock.parse_time("7 am") == 7*60
    assert clock.parse_time("7:05 am") == 7*60 + 5
    assert clock.parse_time("7 pm") == 19*60
    assert clock.parse_time("7:05 pm") == 19*60 + 5

def test_parse_time_12_hour_suffix_variations():
    assert clock.parse_time("7a.m.") == 7*60
    assert clock.parse_time("7 a.m.") == 7*60
    assert clock.parse_time("7 P.M.") == 19*60
    assert clock.parse_time("7p.m.") == 19*60
    assert clock.parse_time("7 pm") == 19*60
    assert clock.parse_time("7pm") == 19*60
    assert clock.parse_time("7:05pm") == 19*60 + 5
    assert clock.parse_time("7:05 p.m.") == 19*60 + 5

def test_parse_time_12_hour_invalid_hour():
    with pytest.raises(ValueError):
        clock.parse_time("0 am")
    with pytest.raises(ValueError):
        clock.parse_time("13 pm")
    with pytest.raises(ValueError):
        clock.parse_time("0 pm")
    with pytest.raises(ValueError):
        clock.parse_time("13 am")

def test_parse_time_12_hour_invalid_minute():
    with pytest.raises(ValueError):
        clock.parse_time("7:6 am")
    with pytest.raises(ValueError):
        clock.parse_time("7:60 am")
    with pytest.raises(ValueError):
        clock.parse_time("7:6 pm")
    with pytest.raises(ValueError):
        clock.parse_time("7:60 pm")

def test_parse_time_12_hour_with_seconds_valid():
    assert clock.parse_time("7:05:00 am") == 7*60 + 5
    assert clock.parse_time("7:05:59 pm") == 19*60 + 5

def test_parse_time_12_hour_with_seconds_invalid_seconds():
    with pytest.raises(ValueError):
        clock.parse_time("7:05:60 am")
    with pytest.raises(ValueError):
        clock.parse_time("7:05:6 pm")

def test_parse_time_invalid_formats():
    with pytest.raises(ValueError):
        clock.parse_time("7")
    with pytest.raises(ValueError):
        clock.parse_time("7:05")
    with pytest.raises(ValueError):
        clock.parse_time("7 am pm")
    with pytest.raises(ValueError):
        clock.parse_time("7:05 xm")
    with pytest.raises(ValueError):
        clock.parse_time("abc")
    with pytest.raises(ValueError):
        clock.parse_time("12:30 xm")
    with pytest.raises(ValueError):
        clock.parse_time("12:30:30 xm")

def test_parse_time_spaces_ignored():
    assert clock.parse_time(" 7 am ") == 7*60
    assert clock.parse_time(" 7:05 pm ") == 19*60 + 5
    assert clock.parse_time("  12:30 am  ") == 30

def test_format_time_valid_range():
    assert clock.format_time(0) == "00:00"
    assert clock.format_time(59) == "00:59"
    assert clock.format_time(60) == "01:00"
    assert clock.format_time(1439) == "23:59"

def test_format_time_invalid_range():
    with pytest.raises(ValueError):
        clock.format_time(-1)
    with pytest.raises(ValueError):
        clock.format_time(1440)
    with pytest.raises(ValueError):
        clock.format_time(2000)
