import pytest
import unicodedata
import columns

def test_display_width_ascii():
    assert columns.display_width("abc") == 3

def test_display_width_wide_char():
    # 'あ' is East Asian Wide (W), counts 2
    assert columns.display_width("あ") == 2

def test_display_width_fullwidth_char():
    # 'Ｈ' (fullwidth H) is East Asian Fullwidth (F), counts 2
    assert columns.display_width("Ｈ") == 2

def test_display_width_combining_mark():
    # 'e' + combining acute accent (U+0301)
    text = "e\u0301"
    # 'e' counts 1, combining mark counts 0
    assert columns.display_width(text) == 1

def test_display_width_zero_width_joiner():
    # ZWJ U+200D counts 0
    text = "a\u200Db"
    # 'a' 1 + ZWJ 0 + 'b' 1 = 2
    assert columns.display_width(text) == 2

def test_display_width_control_character_raises():
    with pytest.raises(ValueError):
        columns.display_width("abc\n")

def test_fit_exact_width_ascii():
    text = "abc"
    assert columns.fit(text, 3) == "abc"

def test_fit_pad_ascii():
    text = "ab"
    assert columns.fit(text, 4) == "ab  "

def test_fit_cut_ascii():
    text = "abcdef"
    # width 4: keep 3 chars + ellipsis
    assert columns.fit(text, 4) == "abc…"

def test_fit_cut_wide_char_not_split():
    # 'あ' counts 2 columns
    text = "あああ"
    # width 5: can fit 2 wide chars (4 cols) + ellipsis (1 col)
    # So keep first two 'あ' (4 cols), add ellipsis
    assert columns.fit(text, 5) == "ああ…"

def test_fit_cut_wide_char_boundary():
    # width 3: can fit one wide char (2 cols) + ellipsis (1 col)
    text = "あああ"
    assert columns.fit(text, 3) == "あ…"

def test_fit_cut_combining_mark_not_separated():
    # 'e' + combining acute accent (1 col)
    text = "e\u0301e\u0301e\u0301"
    # width 2: can fit one base+combining (1 col) + ellipsis (1 col)
    assert columns.fit(text, 2) == "é…"

def test_fit_width_one_wider_than_one():
    text = "abc"
    # width 1: wider than 1, returns ellipsis only
    assert columns.fit(text, 1) == "…"

def test_fit_width_zero_raises():
    with pytest.raises(ValueError):
        columns.fit("abc", 0)

def test_fit_width_negative_raises():
    with pytest.raises(ValueError):
        columns.fit("abc", -1)

def test_row_joins_fitted_cells():
    cells = ["a", "bb", "ccc"]
    widths = [1, 3, 4]
    # fit pads or cuts cells to widths
    expected = "a | bb  | ccc "
    assert columns.row(cells, widths) == expected

def test_row_with_wide_chars():
    cells = ["あ", "b", "c"]
    widths = [2, 1, 1]
    # 'あ' fits exactly width 2, others padded to width 1
    expected = "あ | b | c"
    assert columns.row(cells, widths) == expected

def test_row_with_cut_and_ellipsis():
    cells = ["abcdef", "あいうえお"]
    widths = [4, 5]
    # first cell cut to 3 + ellipsis = 4 cols
    # second cell: 'あいうえお' each 2 cols, width 5 can fit two chars (4 cols) + ellipsis
    expected = "abc… | あい…"
    assert columns.row(cells, widths) == expected
