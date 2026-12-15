import pytest
import dedupe

def test_unique_no_duplicates():
    assert dedupe.unique([1, 2, 3]) == [1, 2, 3]

def test_unique_with_duplicates():
    assert dedupe.unique([3, 1, 3, 2, 1]) == [3, 1, 2]

def test_unique_empty_list():
    assert dedupe.unique([]) == []

def test_unique_all_duplicates():
    assert dedupe.unique([1, 1, 1, 1]) == [1]

def test_unique_key_case_insensitive():
    assert dedupe.unique(['a', 'A', 'b'], key=str.lower) == ['a', 'b']

def test_unique_key_none_behaves_same_as_no_key():
    items = [3, 1, 3, 2, 1]
    assert dedupe.unique(items, key=None) == [3, 1, 2]

def test_unique_key_function_preserves_order():
    items = ['a', 'A', 'b', 'B', 'a']
    result = dedupe.unique(items, key=str.lower)
    assert result == ['a', 'b']

def test_unique_key_function_with_numbers():
    items = [10, 20, 10, 30, 20]
    result = dedupe.unique(items, key=lambda x: x)
    assert result == [10, 20, 30]

def test_unique_key_function_with_complex_objects():
    class Obj:
        def __init__(self, val):
            self.val = val
    objs = [Obj(1), Obj(2), Obj(1), Obj(3)]
    result = dedupe.unique(objs, key=lambda o: o.val)
    assert [o.val for o in result] == [1, 2, 3]

def test_unique_key_function_with_none_values():
    items = [None, None, 1, None, 2]
    result = dedupe.unique(items, key=lambda x: x)
    assert result == [None, 1, 2]

def test_unique_key_function_with_mixed_types():
    items = ['1', 1, '2', 2, '1']
    result = dedupe.unique(items, key=str)
    assert result == ['1', '2']

def test_unique_key_function_returns_constant():
    items = [1, 2, 3]
    result = dedupe.unique(items, key=lambda x: 0)
    assert result == [1]

def test_unique_key_function_raises_exception():
    items = [1, 2, 3]
    def bad_key(x):
        raise ValueError("bad key")
    with pytest.raises(ValueError):
        dedupe.unique(items, key=bad_key)

def test_unique_original_list_not_modified():
    items = [3, 1, 3, 2, 1]
    copy = items[:]
    dedupe.unique(items)
    assert items == copy

def test_unique_with_non_hashable_items():
    items = [[1], [2], [1]]
    with pytest.raises(TypeError):
        dedupe.unique(items)

def test_unique_with_key_on_non_hashable_items():
    items = [[1], [2], [1]]
    result = dedupe.unique(items, key=lambda x: tuple(x))
    assert result == [[1], [2]]

def test_unique_with_key_returning_non_hashable():
    items = [1, 2, 3]
    def key(x):
        return [x]
    with pytest.raises(TypeError):
        dedupe.unique(items, key=key)

def test_unique_with_key_returning_none():
    items = [1, 2, 3]
    result = dedupe.unique(items, key=lambda x: None)
    assert result == [1]

def test_unique_with_key_returning_bool():
    items = [1, 2, 3, 4]
    result = dedupe.unique(items, key=lambda x: x % 2 == 0)
    assert result == [1, 2]

def test_unique_with_key_returning_float():
    items = [1.1, 2.2, 1.1, 3.3]
    result = dedupe.unique(items, key=lambda x: round(x))
    assert result == [1.1, 2.2, 3.3]
