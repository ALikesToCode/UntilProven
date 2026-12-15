import pytest
import ranges

def test_in_range_inside_bounds():
    assert ranges.in_range(5, 0, 10) is True

def test_in_range_equal_low():
    assert ranges.in_range(0, 0, 10) is True

def test_in_range_equal_high():
    assert ranges.in_range(10, 0, 10) is False

def test_in_range_below_low():
    assert ranges.in_range(-1, 0, 10) is False

def test_in_range_above_high():
    assert ranges.in_range(11, 0, 10) is False

def test_in_range_low_greater_than_high_raises():
    with pytest.raises(ValueError):
        ranges.in_range(5, 10, 0)

def test_bucket_of_value_in_first_bucket():
    edges = [0, 10, 20]
    assert ranges.bucket_of(5, edges) == 0

def test_bucket_of_value_on_lower_edge_of_bucket():
    edges = [0, 10, 20]
    assert ranges.bucket_of(10, edges) == 1

def test_bucket_of_value_on_upper_edge_of_bucket():
    edges = [0, 10, 20]
    assert ranges.bucket_of(20, edges) is None

def test_bucket_of_value_below_all_buckets():
    edges = [0, 10, 20]
    assert ranges.bucket_of(-1, edges) is None

def test_bucket_of_value_above_all_buckets():
    edges = [0, 10, 20]
    assert ranges.bucket_of(21, edges) is None

def test_bucket_of_value_on_first_edge():
    edges = [0, 10, 20]
    assert ranges.bucket_of(0, edges) == 0

def test_bucket_of_value_on_last_edge():
    edges = [0, 10, 20]
    assert ranges.bucket_of(20, edges) is None

def test_bucket_of_empty_edges():
    edges = []
    assert ranges.bucket_of(5, edges) is None

def test_bucket_of_single_edge():
    edges = [0]
    assert ranges.bucket_of(0, edges) is None

def test_in_range_low_equals_high():
    with pytest.raises(ValueError):
        ranges.in_range(5, 10, 10)

def test_in_range_float_values():
    assert ranges.in_range(5.5, 0.0, 10.0) is True
    assert ranges.in_range(10.0, 0.0, 10.0) is False

def test_in_range_negative_bounds():
    assert ranges.in_range(-5, -10, 0) is True
    assert ranges.in_range(0, -10, 0) is False

def test_in_range_x_equal_to_low_and_high():
    assert ranges.in_range(10, 10, 20) is True
    assert ranges.in_range(20, 10, 20) is False
