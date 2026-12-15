import pytest
import paging

def test_page_1_returns_first_size_items():
    items = [1, 2, 3, 4, 5]
    assert paging.paginate(items, 1, 2) == [1, 2]

def test_page_2_returns_next_size_items():
    items = [1, 2, 3, 4, 5]
    assert paging.paginate(items, 2, 2) == [3, 4]

def test_last_page_returns_remaining_items():
    items = [1, 2, 3, 4, 5]
    assert paging.paginate(items, 3, 2) == [5]

def test_page_past_end_returns_empty_list():
    items = [1, 2, 3]
    assert paging.paginate(items, 3, 2) == []

def test_page_zero_raises_value_error():
    items = [1, 2, 3]
    with pytest.raises(ValueError):
        paging.paginate(items, 0, 2)

def test_size_zero_raises_value_error():
    items = [1, 2, 3]
    with pytest.raises(ValueError):
        paging.paginate(items, 1, 0)

def test_negative_page_raises_value_error():
    items = [1, 2, 3]
    with pytest.raises(ValueError):
        paging.paginate(items, -1, 2)

def test_negative_size_raises_value_error():
    items = [1, 2, 3]
    with pytest.raises(ValueError):
        paging.paginate(items, 1, -2)

def test_single_item_list_page_1_size_1():
    items = [42]
    assert paging.paginate(items, 1, 1) == [42]

def test_single_item_list_page_2_size_1_returns_empty():
    items = [42]
    assert paging.paginate(items, 2, 1) == []

def test_empty_list_any_page_returns_empty():
    items = []
    assert paging.paginate(items, 1, 1) == []
    assert paging.paginate(items, 10, 5) == []

def test_page_1_size_larger_than_list_returns_all():
    items = [1, 2, 3]
    assert paging.paginate(items, 1, 10) == [1, 2, 3]

def test_page_2_size_larger_than_list_returns_empty():
    items = [1, 2, 3]
    assert paging.paginate(items, 2, 10) == []

def test_page_1_size_1_returns_first_item():
    items = [1, 2, 3]
    assert paging.paginate(items, 1, 1) == [1]

def test_page_3_size_2_returns_last_item():
    items = [1, 2, 3, 4, 5]
    assert paging.paginate(items, 3, 2) == [5]

def test_page_4_size_2_returns_empty():
    items = [1, 2, 3, 4, 5]
    assert paging.paginate(items, 4, 2) == []

def test_large_page_and_size_on_empty_list_returns_empty():
    items = []
    assert paging.paginate(items, 100, 100) == []

def test_page_and_size_are_ints():
    items = [1, 2, 3]
    with pytest.raises(TypeError):
        paging.paginate(items, "1", 2)
    with pytest.raises(TypeError):
        paging.paginate(items, 1, "2")
