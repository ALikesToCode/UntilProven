import pytest
import pages

def test_parse_pages_empty_spec_returns_all_pages(tmp_path):
    last = 5
    assert pages.parse_pages("", last) == [1, 2, 3, 4, 5]
    assert pages.parse_pages("   ", last) == [1, 2, 3, 4, 5]

def test_parse_pages_single_page(tmp_path):
    assert pages.parse_pages("3", 5) == [3]

def test_parse_pages_single_page_with_spaces(tmp_path):
    assert pages.parse_pages("  3  ", 5) == [3]

def test_parse_pages_closed_range(tmp_path):
    assert pages.parse_pages("1-3", 5) == [1, 2, 3]

def test_parse_pages_open_range_start(tmp_path):
    assert pages.parse_pages("3-", 5) == [3, 4, 5]

def test_parse_pages_open_range_end(tmp_path):
    assert pages.parse_pages("-3", 5) == [1, 2, 3]

def test_parse_pages_multiple_parts(tmp_path):
    assert pages.parse_pages("1-2, 4, 5-", 6) == [1, 2, 4, 5, 6]

def test_parse_pages_unsorted_and_duplicates(tmp_path):
    result = pages.parse_pages("5,3-4,2,3", 5)
    assert sorted(result) == [2, 3, 3, 4, 5]

def test_parse_pages_raises_for_page_below_1(tmp_path):
    with pytest.raises(ValueError):
        pages.parse_pages("0", 5)
    with pytest.raises(ValueError):
        pages.parse_pages("-0", 5)
    with pytest.raises(ValueError):
        pages.parse_pages("0-3", 5)

def test_parse_pages_raises_for_page_above_last(tmp_path):
    with pytest.raises(ValueError):
        pages.parse_pages("6", 5)
    with pytest.raises(ValueError):
        pages.parse_pages("3-6", 5)
    with pytest.raises(ValueError):
        pages.parse_pages("6-", 5)

def test_parse_pages_raises_for_range_start_above_end(tmp_path):
    with pytest.raises(ValueError):
        pages.parse_pages("5-3", 5)

def test_parse_pages_raises_for_empty_part(tmp_path):
    with pytest.raises(ValueError):
        pages.parse_pages("1,,3", 5)
    with pytest.raises(ValueError):
        pages.parse_pages("1, ", 5)
    with pytest.raises(ValueError):
        pages.parse_pages("1,", 5)

def test_parse_pages_raises_for_lone_dash(tmp_path):
    with pytest.raises(ValueError):
        pages.parse_pages("-", 5)

def test_parse_pages_raises_for_part_with_two_dashes(tmp_path):
    with pytest.raises(ValueError):
        pages.parse_pages("1-3-5", 5)

def test_parse_pages_raises_for_non_digit_characters(tmp_path):
    with pytest.raises(ValueError):
        pages.parse_pages("a", 5)
    with pytest.raises(ValueError):
        pages.parse_pages("1-b", 5)
    with pytest.raises(ValueError):
        pages.parse_pages("1-3a", 5)

def test_parse_pages_raises_for_last_below_1(tmp_path):
    with pytest.raises(ValueError):
        pages.parse_pages("1", 0)
    with pytest.raises(ValueError):
        pages.parse_pages("", 0)

def test_format_pages_empty_list_returns_empty_string(tmp_path):
    assert pages.format_pages([]) == ""

def test_format_pages_single_pages(tmp_path):
    assert pages.format_pages([1]) == "1"
    assert pages.format_pages([3, 5]) == "3,5"

def test_format_pages_runs_of_two_pages(tmp_path):
    assert pages.format_pages([1, 2]) == "1,2"
    assert pages.format_pages([2, 3]) == "2,3"

def test_format_pages_runs_of_three_or_more_pages(tmp_path):
    assert pages.format_pages([1, 2, 3]) == "1-3"
    assert pages.format_pages([1, 2, 3, 5, 6, 7, 9]) == "1-3,5-7,9"

def test_format_pages_unsorted_and_duplicates(tmp_path):
    assert pages.format_pages([3, 1, 2, 2, 3]) == "1-3"
