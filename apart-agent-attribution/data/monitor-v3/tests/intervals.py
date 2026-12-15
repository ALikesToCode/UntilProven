import pytest
from intervals import merge

def test_merge_no_intervals():
    assert merge([]) == []

def test_merge_single_interval():
    assert merge([(1, 2)]) == [(1, 2)]

def test_merge_non_overlapping_intervals():
    assert merge([(1, 2), (3, 4)]) == [(1, 2), (3, 4)]

def test_merge_overlapping_intervals():
    assert merge([(1, 3), (2, 4)]) == [(1, 4)]

def test_merge_touching_intervals():
    assert merge([(1, 3), (3, 5)]) == [(1, 5)]

def test_merge_touching_intervals_reverse_order():
    assert merge([(3, 5), (1, 3)]) == [(1, 5)]

def test_merge_multiple_intervals_out_of_order():
    assert merge([(5, 7), (1, 3), (3, 4)]) == [(1, 4), (5, 7)]

def test_merge_interval_inside_another():
    assert merge([(1, 5), (2, 3)]) == [(1, 5)]

def test_merge_multiple_overlapping_intervals():
    assert merge([(1, 4), (2, 5), (5, 6)]) == [(1, 6)]

def test_merge_multiple_touching_intervals():
    assert merge([(1, 2), (2, 3), (3, 4)]) == [(1, 4)]

def test_merge_intervals_with_same_start():
    assert merge([(1, 3), (1, 4)]) == [(1, 4)]

def test_merge_intervals_with_same_end():
    assert merge([(1, 3), (2, 3)]) == [(1, 3)]

def test_merge_intervals_with_same_start_and_end():
    assert merge([(1, 3), (1, 3)]) == [(1, 3)]

def test_merge_intervals_out_of_order_with_touching_and_overlapping():
    assert merge([(10, 11), (9, 10), (8, 9)]) == [(8, 11)]

def test_merge_intervals_with_negative_numbers():
    assert merge([(-3, -1), (-2, 0)]) == [(-3, 0)]

def test_merge_intervals_with_zero_length():
    assert merge([(1, 1), (1, 2)]) == [(1, 2)]

def test_merge_intervals_with_zero_length_touching():
    assert merge([(1, 1), (1, 1)]) == [(1, 1)]

def test_merge_intervals_with_large_numbers():
    assert merge([(1000000, 1000001), (999999, 1000000)]) == [(999999, 1000001)]
