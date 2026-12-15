import pytest
from grid import transpose

def test_transpose_square_2x2():
    table = [[1, 2], [3, 4]]
    expected = [[1, 3], [2, 4]]
    assert transpose(table) == expected

def test_transpose_wide_2x3():
    table = [[1, 2, 3], [4, 5, 6]]
    expected = [[1, 4], [2, 5], [3, 6]]
    assert transpose(table) == expected

def test_transpose_tall_3x2():
    table = [[1, 2], [3, 4], [5, 6]]
    expected = [[1, 3, 5], [2, 4, 6]]
    assert transpose(table) == expected

def test_transpose_empty_table():
    table = []
    expected = []
    assert transpose(table) == expected

def test_transpose_empty_rows():
    table = [[], []]
    expected = []
    assert transpose(table) == expected

def test_transpose_single_row():
    table = [[1, 2, 3]]
    expected = [[1], [2], [3]]
    assert transpose(table) == expected

def test_transpose_single_column():
    table = [[1], [2], [3]]
    expected = [[1, 2, 3]]
    assert transpose(table) == expected

def test_transpose_raises_on_unequal_row_lengths():
    table = [[1, 2], [3]]
    with pytest.raises(ValueError):
        transpose(table)

def test_transpose_raises_on_unequal_row_lengths_longer():
    table = [[1, 2, 3], [4, 5]]
    with pytest.raises(ValueError):
        transpose(table)

def test_transpose_raises_on_unequal_row_lengths_three_rows():
    table = [[1, 2], [3, 4], [5]]
    with pytest.raises(ValueError):
        transpose(table)

def test_transpose_raises_on_unequal_row_lengths_empty_and_nonempty():
    table = [[], [1]]
    with pytest.raises(ValueError):
        transpose(table)

def test_transpose_raises_on_unequal_row_lengths_one_empty_row():
    table = [[1, 2], []]
    with pytest.raises(ValueError):
        transpose(table)

def test_transpose_raises_on_non_list_rows():
    table = [[1, 2], (3, 4)]
    with pytest.raises(ValueError):
        transpose(table)

def test_transpose_raises_on_non_list_table():
    table = None
    with pytest.raises(TypeError):
        transpose(table)

def test_transpose_raises_on_non_iterable_row():
    table = [[1, 2], 3]
    with pytest.raises(ValueError):
        transpose(table)
