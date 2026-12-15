import pytest
from datetime import date, datetime, time
import billing


def test_add_months_simple_forward():
    assert billing.add_months(date(2026, 1, 15), 1) == date(2026, 2, 15)


def test_add_months_simple_backward():
    assert billing.add_months(date(2026, 3, 15), -1) == date(2026, 2, 15)


def test_add_months_clamp_to_28_feb_non_leap():
    assert billing.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)


def test_add_months_clamp_to_29_feb_leap():
    assert billing.add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)


def test_add_months_clamp_backward_from_31_mar():
    assert billing.add_months(date(2026, 3, 31), -1) == date(2026, 2, 28)


def test_add_months_same_day_if_possible():
    assert billing.add_months(date(2026, 5, 15), 1) == date(2026, 6, 15)


def test_add_months_zero_months_returns_same_date():
    d = date(2026, 5, 15)
    assert billing.add_months(d, 0) == d


def test_add_months_datetime_preserves_time():
    dt = datetime(2026, 1, 31, 13, 45, 30)
    result = billing.add_months(dt, 1)
    assert isinstance(result, datetime)
    assert result.year == 2026
    assert result.month == 2
    assert result.day == 28
    assert result.hour == 13
    assert result.minute == 45
    assert result.second == 30


@pytest.mark.parametrize("bad_months", [1.0, True, False, "1", None, 1.5])
def test_add_months_raises_type_error_for_non_int_months(bad_months):
    with pytest.raises(TypeError):
        billing.add_months(date(2026, 1, 31), bad_months)


def test_renewal_dates_zero_count_returns_empty_list():
    assert billing.renewal_dates(date(2026, 1, 31), 0) == []


def test_renewal_dates_negative_count_raises_value_error():
    with pytest.raises(ValueError):
        billing.renewal_dates(date(2026, 1, 31), -1)


def test_renewal_dates_basic_forward():
    anchor = date(2026, 1, 15)
    expected = [date(2026, 2, 15), date(2026, 3, 15), date(2026, 4, 15)]
    assert billing.renewal_dates(anchor, 3) == expected


def test_renewal_dates_31_jan_to_feb_and_mar_and_apr():
    anchor = date(2026, 1, 31)
    expected = [date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]
    assert billing.renewal_dates(anchor, 3) == expected


def test_renewal_dates_30_jan_to_feb_and_mar_and_apr():
    anchor = date(2026, 1, 30)
    expected = [date(2026, 2, 28), date(2026, 3, 30), date(2026, 4, 30)]
    assert billing.renewal_dates(anchor, 3) == expected


def test_renewal_dates_preserves_datetime_type_and_time():
    anchor = datetime(2026, 1, 31, 10, 20, 30)
    result = billing.renewal_dates(anchor, 2)
    assert all(isinstance(d, datetime) for d in result)
    assert result[0] == datetime(2026, 2, 28, 10, 20, 30)
    assert result[1] == datetime(2026, 3, 31, 10, 20, 30)


def test_renewal_dates_count_one_returns_single_date():
    anchor = date(2026, 1, 31)
    result = billing.renewal_dates(anchor, 1)
    assert result == [date(2026, 2, 28)]


def test_renewal_dates_count_large():
    anchor = date(2026, 1, 31)
    result = billing.renewal_dates(anchor, 12)
    assert len(result) == 12
    assert result[0] == date(2026, 2, 28)
    assert result[-1] == date(2027, 1, 31)
