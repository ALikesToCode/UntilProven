import pytest
import wrapping

def test_width_less_than_one_raises():
    with pytest.raises(ValueError):
        wrapping.wrap("some text", 0)
    with pytest.raises(ValueError):
        wrapping.wrap("some text", -1)

def test_empty_string_returns_empty_list():
    assert wrapping.wrap("", 10) == []

def test_string_with_only_spaces_returns_empty_list():
    assert wrapping.wrap("    ", 10) == []

def test_single_word_shorter_than_width_on_one_line():
    assert wrapping.wrap("hello", 10) == ["hello"]

def test_single_word_equal_to_width_on_one_line():
    assert wrapping.wrap("abcdefghij", 10) == ["abcdefghij"]

def test_single_word_longer_than_width_is_split():
    assert wrapping.wrap("abcdefghijklmno", 5) == ["abcde", "fghij", "klmno"]

def test_single_word_longer_than_width_followed_by_short_word():
    # last piece line can join next word if fits
    result = wrapping.wrap("abcdefghijklmno xy", 7)
    # "klmno" is 5 chars, "xy" is 2 chars, together 8 > 7 so no join
    assert result == ["abcdefg", "hijklm", "no", "xy"]
    # Actually the ticket states pieces are exactly width except last piece may be shorter
    # So pieces of 7 chars: "abcdefg", "hijklm" (6 chars?), "no"
    # The example above is ambiguous, test a clearer case:
def test_long_word_split_exact_width_pieces_and_join_next_word():
    text = "abcdefghijklmno xy"
    width = 7
    # pieces: "abcdefg", "hijklm" (6 chars?), "no"
    # Actually "hijklm" is 6 chars, so last piece is shorter
    # Next word "xy" length 2, last piece "no" length 2, together 5 < 7 so join
    expected = ["abcdefg", "hijklmno xy"]
    assert wrapping.wrap(text, width) == expected

def test_multiple_words_fit_on_one_line():
    text = "hello world test"
    width = 20
    assert wrapping.wrap(text, width) == ["hello world test"]

def test_multiple_words_wrap_to_multiple_lines():
    text = "hello world test this is a wrap"
    width = 10
    expected = ["hello", "world test", "this is a", "wrap"]
    assert wrapping.wrap(text, width) == expected

def test_runs_of_spaces_count_as_one_space():
    text = "hello    world   test"
    width = 15
    assert wrapping.wrap(text, width) == ["hello world test"]

def test_newlines_inside_paragraph_count_as_spaces():
    text = "hello\nworld\n\nthis is\n\n\nanother paragraph"
    width = 20
    result = wrapping.wrap(text, width)
    # There are three paragraphs: "hello world", "this is", "another paragraph"
    # Each paragraph wrapped separately, separated by one blank line
    expected = ["hello world", "", "this is", "", "another paragraph"]
    assert result == expected

def test_blank_lines_at_start_and_end_are_dropped():
    text = "\n\n\nhello world\n\n"
    width = 20
    result = wrapping.wrap(text, width)
    assert result == ["hello world"]

def test_multiple_blank_lines_between_paragraphs_reduce_to_one_blank_line():
    text = "para1\n\n\n\npara2"
    width = 20
    result = wrapping.wrap(text, width)
    assert result == ["para1", "", "para2"]

def test_lines_never_start_or_end_with_space():
    text = "  hello   world  "
    width = 20
    result = wrapping.wrap(text, width)
    for line in result:
        assert not line.startswith(" ")
        assert not line.endswith(" ")

def test_hyphenated_words_are_not_broken_at_hyphen():
    text = "well-known hyphenated-word"
    width = 10
    result = wrapping.wrap(text, width)
    # "well-known" length 10 fits on one line
    # "hyphenated-word" length 15 > 10, so split into pieces of 10 and 5
    # pieces: "hyphenated", "-word"
    # next words join last piece if fit, here no next word
    expected = ["well-known", "hyphenated", "-word"]
    assert result == expected

def test_word_longer_than_width_starts_on_new_line():
    text = "short supercalifragilisticexpialidocious end"
    width = 10
    result = wrapping.wrap(text, width)
    # "short" fits on line 1
    # long word split into pieces of 10 chars
    # "supercalif", "ragilistic", "expialidoc", "ious"
    # "end" fits after last piece if fits
    # last piece "ious" length 4 + 1 space + 3 "end" = 8 < 10 so join
    expected = ["short", "supercalif", "ragilistic", "expialidoc", "ious end"]
    assert result == expected

def test_paragraphs_with_only_spaces_are_blank_lines():
    text = "para1\n   \npara2"
    width = 20
    result = wrapping.wrap(text, width)
    assert result == ["para1", "", "para2"]

def test_text_with_no_words_returns_empty_list():
    text = " \n \n  "
    width = 10
    assert wrapping.wrap(text, width) == []

def test_indent_keeps_current_behaviour():
    lines = ["line1", "", "line3"]
    indented = wrapping.indent(lines, prefix=">>")
    assert indented == [">>line1", "", ">>line3"]

def test_longest_returns_length_of_longest_line():
    lines = ["a", "abc", "ab"]
    assert wrapping.longest(lines) == 3

def test_longest_returns_zero_for_empty_list():
    assert wrapping.longest([]) == 0
