import math
import pytest
import percentiles

def test_percentile_basic_interpolation():
    assert percentiles.percentile([1, 2, 3, 4], 50) == 2.5
    assert percentiles.percentile([10, 20], 25) == 12.5
    assert percentiles.percentile([15, 20, 35, 40, 50], 40) == 29.0

def test_percentile_returns_float():
    result = percentiles.percentile([1, 2, 3, 4], 50)
    assert isinstance(result, float)

def test_percentile_p_zero_and_hundred():
    values = [10, 20, 30]
    assert percentiles.percentile(values, 0) == float(min(values))
    assert percentiles.percentile(values, 100) == float(max(values))

def test_percentile_p_float_and_int():
    values = [1, 3, 5, 7]
    assert percentiles.percentile(values, 25.0) == 2.5
    assert percentiles.percentile(values, 25) == 2.5

def test_percentile_p_out_of_bounds_raises():
    for invalid_p in [-1, 101, 200, -0.1]:
        with pytest.raises(ValueError):
            percentiles.percentile([1, 2, 3], invalid_p)

def test_percentile_p_bool_raises():
    for invalid_p in [True, False]:
        with pytest.raises(ValueError):
            percentiles.percentile([1, 2, 3], invalid_p)

def test_percentile_empty_input_raises():
    with pytest.raises(ValueError):
        percentiles.percentile([], 50)

def test_percentile_nan_in_values_raises():
    with pytest.raises(ValueError):
        percentiles.percentile([1, 2, float('nan')], 50)

def test_percentile_non_number_in_values_raises():
    with pytest.raises(ValueError):
        percentiles.percentile([1, 2, "a"], 50)

def test_percentile_bool_in_values_raises():
    with pytest.raises(ValueError):
        percentiles.percentile([1, 2, True], 50)

def test_percentile_generator_input():
    gen = (x for x in [10, 20, 30, 40])
    result = percentiles.percentile(gen, 50)
    assert isinstance(result, float)
    assert math.isclose(result, 25.0)

def test_percentile_input_list_not_modified():
    values = [4, 3, 2, 1]
    original = values[:]
    _ = percentiles.percentile(values, 50)
    assert values == original

def test_median_is_percentile_50():
    values = [1, 2, 3, 4, 5]
    assert percentiles.median(values) == percentiles.percentile(values, 50)

def test_mean_unchanged_behavior():
    values = [1, 2, 3, 4]
    expected = sum(values) / len(values)
    assert percentiles.mean(values) == expected

def test_percentile_single_value():
    assert percentiles.percentile([42], 0) == 42.0
    assert percentiles.percentile([42], 50) == 42.0
    assert percentiles.percentile([42], 100) == 42.0

def test_percentile_two_values_interpolation():
    values = [10, 20]
    assert percentiles.percentile(values, 0) == 10.0
    assert percentiles.percentile(values, 100) == 20.0
    assert percentiles.percentile(values, 50) == 15.0

def test_percentile_large_input():
    values = list(range(1000))
    p = 33.3
    result = percentiles.percentile(values, p)
    pos = (len(values) - 1) * p / 100
    floor = int(pos)
    ceil = min(floor + 1, len(values) - 1)
    expected = values[floor] + (pos - floor) * (values[ceil] - values[floor])
    assert math.isclose(result, expected)

def test_percentile_input_tuple():
    values = (1, 3, 5, 7)
    result = percentiles.percentile(values, 75)
    assert isinstance(result, float)

def test_percentile_input_set():
    values = {1, 2, 3, 4}
    result = percentiles.percentile(values, 50)
    assert isinstance(result, float)

def test_percentile_input_with_duplicates():
    values = [1, 2, 2, 3, 4]
    result = percentiles.percentile(values, 50)
    assert isinstance(result, float)
