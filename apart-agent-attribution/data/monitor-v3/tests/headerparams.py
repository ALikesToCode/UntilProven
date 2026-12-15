import pytest
from headers import parse_params


def test_simple_params():
    result = parse_params('text/html; charset="utf-8"; q=0.5')
    assert result == {'charset': 'utf-8', 'q': '0.5'}


def test_spaces_around_name_and_value():
    result = parse_params('text/html;  charset = "utf-8" ; q = 0.5 ')
    assert result == {'charset': 'utf-8', 'q': '0.5'}


def test_name_lowercased():
    result = parse_params('text/html; CHARSET="utf-8"; Q=0.5')
    assert result == {'charset': 'utf-8', 'q': '0.5'}


def test_value_case_preserved():
    result = parse_params('text/html; charset="UTF-8"; q=0.5')
    assert result == {'charset': 'UTF-8', 'q': '0.5'}


def test_quoted_value_with_semicolon_and_equal():
    result = parse_params('text/html; filename="a;b=c.txt"; q=0.5')
    assert result == {'filename': 'a;b=c.txt', 'q': '0.5'}


def test_quoted_value_with_escaped_quote_and_backslash():
    result = parse_params(r'text/html; filename="a\"b\\c.txt"; q=0.5')
    assert result == {'filename': 'a"b\\c.txt', 'q': '0.5'}


def test_escaped_backslash_and_quote_combined():
    result = parse_params(r'text/html; filename="a\\\"b.txt"')
    assert result == {'filename': 'a\\"b.txt'}


def test_duplicate_names_first_wins():
    result = parse_params('text/html; charset="utf-8"; CHARSET="latin1"; q=0.5; Q=0.6')
    assert result == {'charset': 'utf-8', 'q': '0.5'}


def test_empty_parts_skipped():
    result = parse_params('text/html;;; charset="utf-8"; ; q=0.5;')
    assert result == {'charset': 'utf-8', 'q': '0.5'}


def test_part_without_equal_raises():
    with pytest.raises(ValueError):
        parse_params('text/html; charset')


def test_empty_name_raises():
    with pytest.raises(ValueError):
        parse_params('text/html; =value')


def test_unquoted_value_with_space_raises():
    with pytest.raises(ValueError):
        parse_params('text/html; charset=utf 8')


def test_unquoted_value_with_quote_raises():
    with pytest.raises(ValueError):
        parse_params('text/html; charset=utf"8')


def test_text_after_closing_quote_raises():
    with pytest.raises(ValueError):
        parse_params('text/html; filename="abc"x')


def test_unterminated_quoted_string_raises():
    with pytest.raises(ValueError):
        parse_params('text/html; filename="abc')


def test_value_with_escaped_semicolon_and_equal():
    result = parse_params(r'text/html; filename="a\;b\=c.txt"')
    assert result == {'filename': 'a;b=c.txt'}


def test_value_with_escaped_backslash_only():
    result = parse_params(r'text/html; filename="a\\b.txt"')
    assert result == {'filename': 'a\\b.txt'}


def test_value_with_multiple_escaped_chars():
    result = parse_params(r'text/html; filename="a\\\;b\=c\"d.txt"')
    assert result == {'filename': 'a\\;b=c"d.txt'}


def test_empty_value_token():
    result = parse_params('text/html; empty=; q=0.5')
    assert result == {'empty': '', 'q': '0.5'}


def test_value_token_without_quotes_and_no_spaces():
    result = parse_params('text/html; token=value123; q=0.5')
    assert result == {'token': 'value123', 'q': '0.5'}
