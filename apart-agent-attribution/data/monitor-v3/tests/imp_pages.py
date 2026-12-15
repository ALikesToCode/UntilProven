import pytest
import pager

def test_page_1_returns_first_page_items():
    items = list(range(10))
    assert pager.page_slice(items, 1, 3) == [0, 1, 2]

def test_page_2_returns_second_page_items():
    items = list(range(10))
    assert pager.page_slice(items, 2, 3) == [3, 4, 5]

def test_page_3_returns_third_page_items():
    items = list(range(10))
    assert pager.page_slice(items, 3, 3) == [6, 7, 8]

def test_page_4_returns_last_page_items():
    items = list(range(10))
    assert pager.page_slice(items, 4, 3) == [9]

def test_page_past_end_returns_empty_list():
    items = list(range(10))
    assert pager.page_slice(items, 5, 3) == []

def test_page_zero_raises_value_error():
    items = list(range(10))
    with pytest.raises(ValueError):
        pager.page_slice(items, 0, 3)

def test_page_negative_raises_value_error():
    items = list(range(10))
    with pytest.raises(ValueError):
        pager.page_slice(items, -1, 3)

def test_size_zero_raises_value_error():
    items = list(range(10))
    with pytest.raises(ValueError):
        pager.page_slice(items, 1, 0)

def test_size_negative_raises_value_error():
    items = list(range(10))
    with pytest.raises(ValueError):
        pager.page_slice(items, 1, -1)

def test_empty_items_returns_empty_list_for_any_valid_page():
    items = []
    assert pager.page_slice(items, 1, 3) == []
    assert pager.page_slice(items, 2, 3) == []

def test_single_item_page_size_1_page_1():
    items = [42]
    assert pager.page_slice(items, 1, 1) == [42]

def test_single_item_page_size_1_page_2_returns_empty():
    items = [42]
    assert pager.page_slice(items, 2, 1) == []

def test_large_page_size_returns_all_items_on_page_1():
    items = list(range(5))
    assert pager.page_slice(items, 1, 10) == items

def test_large_page_size_page_2_returns_empty():
    items = list(range(5))
    assert pager.page_slice(items, 2, 10) == []

def test_non_list_iterable_items():
    items = tuple(range(6))
    assert pager.page_slice(items, 2, 2) == [2, 3]

def test_page_and_size_are_ints_enforced():
    items = list(range(10))
    with pytest.raises(TypeError):
        pager.page_slice(items, "1", 3)
    with pytest.raises(TypeError):
        pager.page_slice(items, 1, "3")

def test_items_can_be_empty_list_and_size_1_page_1():
    items = []
    assert pager.page_slice(items, 1, 1) == []

def test_items_can_be_empty_list_and_size_1_page_2():
    items = []
    assert pager.page_slice(items, 2, 1) == []

def test_items_with_non_integer_elements():
    items = ["a", "b", "c", "d"]
    assert pager.page_slice(items, 1, 2) == ["a", "b"]
    assert pager.page_slice(items, 2, 2) == ["c", "d"]
    assert pager.page_slice(items, 3, 2) == []
