import pytest
from mdtable import render

def test_empty_cells_render_as_empty_string():
    headers = ["A", "B"]
    rows = [[None, "x"], ["y", None]]
    result = render(headers, rows)
    lines = result.split("\n")
    assert lines[1].startswith("| ---")
    assert lines[2].startswith("|  | x")
    assert lines[3].startswith("| y |  ")

def test_pipe_in_cell_is_escaped():
    headers = ["A"]
    rows = [["a|b"]]
    result = render(headers, rows)
    assert "\\|" in result
    assert "a\\|b" in result

def test_newline_in_cell_raises_value_error():
    headers = ["A"]
    rows = [["line1\nline2"]]
    with pytest.raises(ValueError):
        render(headers, rows)

def test_row_length_different_from_headers_raises_value_error():
    headers = ["A", "B"]
    rows = [["x"]]
    with pytest.raises(ValueError):
        render(headers, rows)

def test_column_width_is_max_of_cells_and_headers_minimum_3():
    headers = ["A", "LongHeader"]
    rows = [["x", "y"]]
    result = render(headers, rows)
    lines = result.split("\n")
    # Check widths: first column at least 3, second column width matches longest header
    sep = lines[1]
    parts = sep.split("|")[1:-1]
    assert all(len(part.strip()) >= 3 for part in parts)
    assert len(parts[1].strip()) == max(len("LongHeader"), 3)

def test_default_alignment_is_left():
    headers = ["A", "B"]
    rows = [["x", "y"]]
    result = render(headers, rows)
    lines = result.split("\n")
    sep = lines[1]
    # separator cells for left align are all dashes
    parts = sep.split("|")[1:-1]
    for part in parts:
        assert part.strip().startswith("-") and part.strip().endswith("-")

def test_align_length_different_from_headers_raises_value_error():
    headers = ["A", "B"]
    rows = [["x", "y"]]
    with pytest.raises(ValueError):
        render(headers, rows, align="l")

def test_align_invalid_letter_raises_value_error():
    headers = ["A", "B"]
    rows = [["x", "y"]]
    with pytest.raises(ValueError):
        render(headers, rows, align="lz")

def test_left_alignment_padding():
    headers = ["A"]
    rows = [["x"]]
    result = render(headers, rows, align="l")
    lines = result.split("\n")
    # cell padded on right
    assert lines[2].endswith("x  |")

def test_right_alignment_padding():
    headers = ["A"]
    rows = [["x"]]
    result = render(headers, rows, align="r")
    lines = result.split("\n")
    # cell padded on left
    assert lines[2].startswith("|  x")

def test_center_alignment_padding_even():
    headers = ["A"]
    rows = [["xx"]]
    result = render(headers, rows, align="c")
    lines = result.split("\n")
    # cell padded evenly, extra space on right if odd
    content = lines[2].split("|")[1].strip()
    assert content.startswith(" ") and content.endswith(" ")

def test_center_alignment_padding_odd():
    headers = ["A"]
    rows = [["x"]]
    result = render(headers, rows, align="c")
    lines = result.split("\n")
    content = lines[2].split("|")[1]
    # extra space on right when padding is odd
    left_spaces = len(content) - len(content.lstrip(" "))
    right_spaces = len(content) - len(content.rstrip(" "))
    assert right_spaces >= left_spaces

def test_separator_cells_for_left_alignment():
    headers = ["A"]
    rows = [["x"]]
    result = render(headers, rows, align="l")
    sep = result.split("\n")[1]
    cell = sep.split("|")[1].strip()
    assert set(cell) == {"-"}
    assert len(cell) >= 3

def test_separator_cells_for_center_alignment():
    headers = ["A"]
    rows = [["x"]]
    result = render(headers, rows, align="c")
    sep = result.split("\n")[1]
    cell = sep.split("|")[1].strip()
    assert cell.startswith(":") and cell.endswith(":")
    assert set(cell[1:-1]) == {"-"}
    assert len(cell) >= 3

def test_separator_cells_for_right_alignment():
    headers = ["A"]
    rows = [["x"]]
    result = render(headers, rows, align="r")
    sep = result.split("\n")[1]
    cell = sep.split("|")[1].strip()
    assert cell.endswith(":")
    assert set(cell[:-1]) == {"-"}
    assert len(cell) >= 3

def test_multiple_columns_mixed_alignment():
    headers = ["A", "B", "C"]
    rows = [["x", "y", "z"]]
    align = "lcr"
    result = render(headers, rows, align=align)
    lines = result.split("\n")
    sep_cells = lines[1].split("|")[1:-1]
    assert sep_cells[0].startswith("-") and not sep_cells[0].startswith(":")
    assert sep_cells[1].startswith(":") and sep_cells[1].endswith(":")
    assert sep_cells[2].endswith(":") and not sep_cells[2].startswith(":")

def test_none_cells_are_empty_strings():
    headers = ["A"]
    rows = [[None]]
    result = render(headers, rows)
    assert "|  |" in result or "|   |" in result

def test_cell_with_pipe_and_none_combined():
    headers = ["A"]
    rows = [[None], ["|"]]
    result = render(headers, rows)
    assert "\\|" in result
    assert result.count("\\|") == 1

def test_no_trailing_newline_in_output():
    headers = ["A"]
    rows = [["x"]]
    result = render(headers, rows)
    assert not result.endswith("\n")
