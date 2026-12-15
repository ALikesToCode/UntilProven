import pytest
from averages import average

def test_average_skips_none_and_averages_rest():
    assert average([1, None, 3]) == 2.0

def test_average_all_none_raises_value_error():
    with pytest.raises(ValueError):
        average([None, None])

def test_average_empty_list_raises_value_error():
    with pytest.raises(ValueError):
        average([])

def test_average_single_value():
    assert average([5]) == 5.0

def test_average_single_none_raises_value_error():
    with pytest.raises(ValueError):
        average([None])

def test_average_multiple_values_no_none():
    assert average([1, 2, 3, 4]) == 2.5

def test_average_multiple_values_some_none():
    assert average([None, 2, None, 4]) == 3.0

def test_average_all_none_and_values_raises_value_error():
    with pytest.raises(ValueError):
        average([None, None, None])

def test_average_float_values_and_none():
    assert average([1.5, None, 2.5]) == 2.0

def test_average_negative_values_and_none():
    assert average([-1, None, -3]) == -2.0

def test_average_zero_and_none():
    assert average([0, None, 0]) == 0.0

def test_average_iterable_input_with_none():
    assert average(iter([1, None, 3])) == 2.0

def test_average_generator_input_with_none():
    def gen():
        yield 1
        yield None
        yield 3
    assert average(gen()) == 2.0

def test_average_raises_value_error_for_iterable_all_none():
    def gen():
        yield None
        yield None
    with pytest.raises(ValueError):
        average(gen())

def test_average_raises_value_error_for_iterable_empty():
    def gen():
        if False:
            yield 1
    with pytest.raises(ValueError):
        average(gen())
