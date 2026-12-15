import pytest
import nested

def test_flatten_depth_none_flattens_completely():
    assert nested.flatten([1, [2, [3, [4]]]], depth=None) == [1, 2, 3, 4]

def test_flatten_depth_zero_returns_copy():
    original = [1, [2, [3, [4]]]]
    result = nested.flatten(original, depth=0)
    assert result == original
    assert result is not original

def test_flatten_depth_one_removes_one_level():
    assert nested.flatten([1, [2, [3, [4]]]], depth=1) == [1, 2, [3, [4]]]

def test_flatten_depth_two_removes_two_levels():
    assert nested.flatten([1, [2, [3, [4]]]], depth=2) == [1, 2, 3, [4]]

def test_flatten_depth_three_removes_three_levels():
    assert nested.flatten([1, [2, [3, [4]]]], depth=3) == [1, 2, 3, 4]

def test_flatten_depth_greater_than_nesting_flattens_completely():
    assert nested.flatten([1, [2, [3, [4]]]], depth=10) == [1, 2, 3, 4]

def test_flatten_empty_list_returns_empty_list():
    assert nested.flatten([], depth=1) == []

def test_flatten_list_with_no_nesting_returns_same_list_copy():
    original = [1, 2, 3]
    result = nested.flatten(original, depth=1)
    assert result == original
    assert result is not original

def test_flatten_strings_are_not_split():
    items = ['abc', ['def', ['ghi']]]
    assert nested.flatten(items, depth=1) == ['abc', 'def', ['ghi']]
    assert nested.flatten(items, depth=None) == ['abc', 'def', 'ghi']

def test_flatten_strings_inside_nested_lists_not_split():
    items = [['abc'], [['def']]]
    assert nested.flatten(items, depth=1) == ['abc', ['def']]
    assert nested.flatten(items, depth=2) == ['abc', 'def']

def test_flatten_with_negative_depth_raises_value_error():
    with pytest.raises(ValueError):
        nested.flatten([1, 2], depth=-1)

def test_flatten_with_non_list_iterables_not_flattened():
    # Only lists are flattened, tuples remain
    items = [1, (2, 3), [4, [5]]]
    assert nested.flatten(items, depth=1) == [1, (2, 3), 4, [5]]

def test_flatten_depth_zero_returns_new_list_not_same_reference():
    original = [1, [2]]
    result = nested.flatten(original, depth=0)
    assert result == original
    assert result is not original

def test_flatten_depth_one_with_empty_sublists():
    items = [1, [], [2, []]]
    assert nested.flatten(items, depth=1) == [1, 2, []]

def test_flatten_depth_none_with_empty_sublists():
    items = [1, [], [2, []]]
    assert nested.flatten(items, depth=None) == [1, 2]

def test_flatten_depth_one_with_mixed_types():
    items = [1, ['a', ['b']], 3]
    assert nested.flatten(items, depth=1) == [1, 'a', ['b'], 3]

def test_flatten_depth_two_with_mixed_types():
    items = [1, ['a', ['b']], 3]
    assert nested.flatten(items, depth=2) == [1, 'a', 'b', 3]

def test_flatten_depth_none_with_mixed_types():
    items = [1, ['a', ['b']], 3]
    assert nested.flatten(items, depth=None) == [1, 'a', 'b', 3]

def test_flatten_depth_one_with_nested_empty_lists():
    items = [[[[[]]]]]
    assert nested.flatten(items, depth=1) == [[[[]]]]

def test_flatten_depth_two_with_nested_empty_lists():
    items = [[[[[]]]]]
    assert nested.flatten(items, depth=2) == [[[]]]
