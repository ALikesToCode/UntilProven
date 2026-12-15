import pytest
from money import split_amount

def test_split_amount_basic_equal_parts():
    assert split_amount(100, 4) == [25, 25, 25, 25]

def test_split_amount_with_remainder():
    result = split_amount(100, 3)
    assert sum(result) == 100
    assert result == [34, 33, 33]

def test_split_amount_one_part():
    assert split_amount(50, 1) == [50]

def test_split_amount_parts_greater_than_cents():
    result = split_amount(3, 5)
    assert sum(result) == 3
    assert result.count(1) == 3
    assert result.count(0) == 2

def test_split_amount_zero_cents():
    assert split_amount(0, 3) == [0, 0, 0]

def test_split_amount_parts_is_zero_raises():
    with pytest.raises(ValueError):
        split_amount(100, 0)

def test_split_amount_parts_negative_raises():
    with pytest.raises(ValueError):
        split_amount(100, -1)

def test_split_amount_cents_zero_parts_one():
    assert split_amount(0, 1) == [0]

def test_split_amount_cents_less_than_parts():
    result = split_amount(2, 5)
    assert sum(result) == 2
    assert result.count(1) == 2
    assert result.count(0) == 3

def test_split_amount_large_cents_and_parts():
    cents = 10_000
    parts = 3
    result = split_amount(cents, parts)
    assert sum(result) == cents
    assert result.count(3334) == 1
    assert result.count(3333) == 2

def test_split_amount_parts_one_and_cents_zero():
    assert split_amount(0, 1) == [0]

def test_split_amount_parts_one_and_cents_nonzero():
    assert split_amount(123, 1) == [123]

def test_split_amount_parts_equals_cents():
    result = split_amount(5, 5)
    assert sum(result) == 5
    assert result == [1, 1, 1, 1, 1]

def test_split_amount_parts_equals_cents_plus_one():
    result = split_amount(5, 6)
    assert sum(result) == 5
    assert result.count(1) == 5
    assert result.count(0) == 1

def test_split_amount_large_parts_small_cents():
    result = split_amount(3, 100)
    assert sum(result) == 3
    assert result.count(1) == 3
    assert result.count(0) == 97

def test_split_amount_parts_is_float_raises():
    with pytest.raises(TypeError):
        split_amount(100, 2.5)

def test_split_amount_cents_is_float():
    result = split_amount(100.0, 3)
    assert sum(result) == 100
    assert result == [34, 33, 33]

def test_split_amount_cents_negative():
    result = split_amount(-3, 2)
    assert sum(result) == -3
    assert result.count(-2) == 1
    assert result.count(-1) == 1

def test_split_amount_parts_is_string_raises():
    with pytest.raises(TypeError):
        split_amount(100, "3")
