import pytest
from envfile import parse_env

def test_empty_string_returns_empty_dict():
    assert parse_env('') == {}

def test_blank_lines_are_skipped():
    text = "\n\n\n"
    assert parse_env(text) == {}

def test_lines_starting_with_hash_are_skipped():
    text = "#comment\n# another comment\n"
    assert parse_env(text) == {}

def test_single_key_value_pair():
    text = "KEY=value"
    assert parse_env(text) == {"KEY": "value"}

def test_key_value_with_spaces_around_equals():
    text = "KEY = value"
    assert parse_env(text) == {"KEY": "value"}

def test_key_value_with_multiple_equals_in_value():
    text = "URL=a=b=c"
    assert parse_env(text) == {"URL": "a=b=c"}

def test_value_with_double_quotes_stripped():
    text = 'KEY="value"'
    assert parse_env(text) == {"KEY": "value"}

def test_value_with_single_quotes_stripped():
    text = "KEY='value'"
    assert parse_env(text) == {"KEY": "value"}

def test_value_with_mismatched_quotes_kept_as_is():
    text = 'KEY="value\''
    assert parse_env(text) == {"KEY": '"value\''}

def test_value_with_quotes_inside_kept():
    text = 'KEY="a=\'b\'"'
    assert parse_env(text) == {"KEY": "a='b'"}

def test_value_with_quotes_and_equals_inside():
    text = 'URL="a=b=c"'
    assert parse_env(text) == {"URL": "a=b=c"}

def test_multiple_lines_with_comments_and_blank_lines():
    text = """
# comment line
KEY1=value1

# another comment
KEY2='value2'
KEY3="value3"
"""
    expected = {
        "KEY1": "value1",
        "KEY2": "value2",
        "KEY3": "value3"
    }
    assert parse_env(text) == expected

def test_key_with_spaces_is_stripped():
    text = "  KEY  =  value  "
    assert parse_env(text) == {"KEY": "value"}

def test_value_with_only_quotes_stripped_to_empty():
    text = 'KEY=""'
    assert parse_env(text) == {"KEY": ""}

def test_value_with_single_quote_only_stripped_to_empty():
    text = "KEY=''"
    assert parse_env(text) == {"KEY": ""}

def test_line_with_only_hash_and_spaces_is_skipped():
    text = "   # comment"
    assert parse_env(text) == {}

def test_line_with_hash_not_at_start_is_parsed():
    text = "KEY=value#notacomment"
    assert parse_env(text) == {"KEY": "value#notacomment"}

def test_line_with_no_equals_raises_error():
    text = "KEYvalue"
    with pytest.raises(ValueError):
        parse_env(text)

def test_line_with_empty_key_and_value():
    text = "="
    assert parse_env(text) == {"": ""}
