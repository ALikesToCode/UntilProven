import pytest
from csvline import split_line

def test_simple_no_quotes():
    assert split_line("a,b,c") == ["a", "b", "c"]

def test_simple_with_spaces():
    assert split_line(" a , b , c ") == ["a", "b", "c"]

def test_quoted_field_with_comma():
    assert split_line('a,"b,c",d') == ["a", "b,c", "d"]

def test_quoted_field_without_comma():
    assert split_line('a,"bc",d') == ["a", "bc", "d"]

def test_quoted_field_with_spaces_inside():
    assert split_line('a," b c ",d') == ["a", " b c ", "d"]

def test_quoted_field_with_doubled_quotes():
    assert split_line('a,"b""c",d') == ["a", 'b"c', "d"]

def test_quoted_field_with_comma_and_doubled_quotes():
    assert split_line('a,"b,""c,d",e') == ["a", 'b,"c,d', "e"]

def test_empty_fields():
    assert split_line('a,,c') == ["a", "", "c"]

def test_empty_quoted_field():
    assert split_line('a,"",c') == ["a", "", "c"]

def test_field_with_only_quotes():
    assert split_line('a,"""",c') == ["a", '"', "c"]

def test_field_with_escaped_quotes_and_comma():
    assert split_line('a,"b,""c"",d",e') == ["a", 'b,"c",d', "e"]

def test_field_with_leading_and_trailing_spaces_outside_quotes():
    assert split_line(' a , "b,c" , d ') == ["a", "b,c", "d"]

def test_field_with_quotes_and_spaces_inside_quotes():
    assert split_line('a," b ""c"" d ",e') == ["a", ' b "c" d ', "e"]

def test_field_with_only_comma_inside_quotes():
    assert split_line('a,",",c') == ["a", ",", "c"]

def test_field_with_multiple_quoted_fields():
    assert split_line('"a,b","c,d","e,f"') == ["a,b", "c,d", "e,f"]

def test_field_with_unbalanced_quotes():
    # Behaviour not specified, but test that it does not crash and returns something reasonable
    # We expect the field to be taken literally if quotes are unbalanced
    assert split_line('a,"b,c,d') == ["a", "b,c,d"]

def test_field_with_quotes_and_no_commas():
    assert split_line('"abc"') == ["abc"]

def test_field_with_only_quotes():
    assert split_line('""') == [""]

def test_field_with_escaped_quotes_only():
    assert split_line('"""a"""') == ['"a"']

def test_field_with_multiple_doubled_quotes():
    assert split_line('"a""b""c"') == ['a"b"c']
