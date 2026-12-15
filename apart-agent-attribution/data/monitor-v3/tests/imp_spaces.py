import pytest
import cleaner

def test_clean_strips_leading_spaces():
    assert cleaner.clean("  hello") == "hello"

def test_clean_strips_trailing_spaces():
    assert cleaner.clean("hello  ") == "hello"

def test_clean_strips_leading_and_trailing_spaces():
    assert cleaner.clean("  hello  ") == "hello"

def test_clean_replaces_double_spaces_inside():
    assert cleaner.clean("a  b") == "a b"

def test_clean_replaces_multiple_spaces_inside():
    assert cleaner.clean("a   b") == "a b"

def test_clean_replaces_tabs_inside():
    assert cleaner.clean("a\tb") == "a b"

def test_clean_replaces_multiple_tabs_inside():
    assert cleaner.clean("a\t\tb") == "a b"

def test_clean_replaces_mixed_spaces_and_tabs_inside():
    assert cleaner.clean("a \t  b") == "a b"

def test_clean_replaces_newlines_inside():
    assert cleaner.clean("a\nb") == "a b"

def test_clean_replaces_multiple_newlines_inside():
    assert cleaner.clean("a\n\nb") == "a b"

def test_clean_replaces_mixed_whitespace_inside():
    assert cleaner.clean("a \t\n b") == "a b"

def test_clean_empty_string():
    assert cleaner.clean("") == ""

def test_clean_only_whitespace_string():
    assert cleaner.clean(" \t\n ") == ""

def test_terms_splits_on_single_space():
    assert cleaner.terms("a b") == ["a", "b"]

def test_terms_splits_on_multiple_spaces():
    assert cleaner.terms("a  b") == ["a", "b"]

def test_terms_splits_on_tabs_and_newlines():
    assert cleaner.terms("a\tb\nc") == ["a", "b", "c"]

def test_terms_empty_string_returns_empty_list():
    assert cleaner.terms("") == []

def test_terms_only_whitespace_returns_empty_list():
    assert cleaner.terms(" \t\n ") == []

def test_terms_preserves_order_of_words():
    assert cleaner.terms("  first \t second\nthird  ") == ["first", "second", "third"]
