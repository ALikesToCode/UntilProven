import pytest
from hunks import parse_header, Hunk


def test_parse_header_basic_counts():
    h = parse_header("@@ -12,7 +12,9 @@ def main():")
    assert h.old_start == 12
    assert h.old_count == 7
    assert h.new_start == 12
    assert h.new_count == 9
    assert h.section == "def main():"
    assert h.size() == 9


def test_parse_header_count_left_out_defaults_to_1():
    h = parse_header("@@ -3 +3 @@")
    assert h.old_start == 3
    assert h.old_count == 1
    assert h.new_start == 3
    assert h.new_count == 1
    assert h.section == ""
    assert h.size() == 1


def test_parse_header_count_zero_allowed():
    h = parse_header("@@ -0,0 +1,2 @@")
    assert h.old_start == 0
    assert h.old_count == 0
    assert h.new_start == 1
    assert h.new_count == 2
    assert h.section == ""
    assert h.size() == 2


def test_parse_header_section_with_leading_spaces_after_first_removed():
    h = parse_header("@@ -1 +1 @@  section with  spaces")
    assert h.section == "section with  spaces"


def test_parse_header_section_empty_when_none():
    h = parse_header("@@ -1 +1 @@")
    assert h.section == ""


def test_parse_header_section_keeps_internal_spaces():
    h = parse_header("@@ -1 +1 @@  multiple   spaces  here")
    assert h.section == "multiple   spaces  here"


def test_parse_header_line_ending_with_lf():
    line = "@@ -1 +1 @@ section\n"
    h = parse_header(line.rstrip("\n"))
    assert h.section == "section"


def test_parse_header_line_ending_with_crlf():
    line = "@@ -1 +1 @@ section\r\n"
    h = parse_header(line.rstrip("\r\n"))
    assert h.section == "section"


def test_parse_header_raises_value_error_if_not_starting_with_at_at_dash():
    with pytest.raises(ValueError):
        parse_header("not a header")


def test_parse_header_raises_value_error_if_missing_space_before_plus():
    with pytest.raises(ValueError):
        parse_header("@@ -1,2+3,4 @@")


def test_parse_header_raises_value_error_if_missing_space_before_closing_at_at():
    with pytest.raises(ValueError):
        parse_header("@@ -1,2 +3,4@@")


def test_parse_header_raises_value_error_if_closing_at_at_followed_by_non_space_non_eol():
    with pytest.raises(ValueError):
        parse_header("@@ -1,2 +3,4 @@x")


def test_parse_header_raises_value_error_if_start_zero_and_count_above_zero_old():
    with pytest.raises(ValueError):
        parse_header("@@ -0,1 +1,1 @@")


def test_parse_header_raises_value_error_if_start_zero_and_count_above_zero_new():
    with pytest.raises(ValueError):
        parse_header("@@ -1,1 +0,1 @@")


def test_parse_header_raises_value_error_if_text_after_closing_at_at_not_space_or_eol():
    with pytest.raises(ValueError):
        parse_header("@@ -1,1 +1,1 @@x")


def test_old_range_returns_correct_range():
    h = parse_header("@@ -3,2 +4,3 @@")
    assert list(h.old_range()) == [3, 4]


def test_new_range_returns_correct_range():
    h = parse_header("@@ -3,2 +4,3 @@")
    assert list(h.new_range()) == [4, 5, 6]


def test_size_returns_max_of_counts():
    h = parse_header("@@ -3,2 +4,3 @@")
    assert h.size() == 3


def test_section_keeps_trailing_spaces():
    h = parse_header("@@ -1 +1 @@  trailing spaces  ")
    assert h.section == "trailing spaces  "
