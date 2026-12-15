import pytest
from querystring import build_query, parse_query, with_query

def test_build_query_simple_string():
    assert build_query({'a': 'b'}) == 'a=b'

def test_build_query_space_encoded():
    assert build_query({'a': 'b c'}) == 'a=b%20c'

def test_build_query_slash_encoded():
    assert build_query({'a': 'b/c'}) == 'a=b%2Fc'

def test_build_query_true_false_lowercase():
    assert build_query({'a': True, 'b': False}) == 'a=true&b=false'

def test_build_query_none_omitted():
    assert build_query({'a': None, 'b': 'x'}) == 'b=x'

def test_build_query_list_repeats_key():
    assert build_query({'a': ['x', 'y']}) == 'a=x&a=y'

def test_build_query_list_omits_none_items():
    assert build_query({'a': ['x', None, 'y']}) == 'a=x&a=y'

def test_build_query_empty_list_omits_key():
    assert build_query({'a': []}) == ''

def test_build_query_int_and_float():
    assert build_query({'a': 1, 'b': 2.5}) == 'a=1&b=2.5'

def test_build_query_bytes_raises():
    with pytest.raises(TypeError):
        build_query({'a': b'bytes'})

def test_build_query_dict_raises():
    with pytest.raises(TypeError):
        build_query({'a': {'x': 1}})

def test_build_query_key_encoding():
    assert build_query({'a b': 'c d'}) == 'a%20b=c%20d'

def test_build_query_value_encoding_reserved_chars():
    assert build_query({'a': 'x~.-_'}) == 'a=x~.-_'

def test_build_query_order_preserved():
    d = {'a': '1', 'b': '2', 'c': '3'}
    assert build_query(d) == 'a=1&b=2&c=3'

def test_parse_query_simple():
    assert parse_query('a=b') == {'a': ['b']}

def test_parse_query_leading_question_mark():
    assert parse_query('?a=b') == {'a': ['b']}

def test_parse_query_plus_decodes_space():
    assert parse_query('a+b=c+d') == {'a b': ['c d']}

def test_parse_query_percent_decoding():
    assert parse_query('a%20b=c%20d') == {'a b': ['c d']}

def test_parse_query_empty_pairs_skipped():
    assert parse_query('a=1&&b=2&') == {'a': ['1'], 'b': ['2']}

def test_parse_query_no_equal_value_empty_string():
    assert parse_query('a') == {'a': ['']}

def test_parse_query_multiple_values_for_key():
    assert parse_query('a=1&a=2') == {'a': ['1', '2']}

def test_with_query_uses_build_query_behavior():
    url = 'http://example.com'
    params = {'a': 'b c', 'd': True}
    result = with_query(url, params)
    assert result == 'http://example.com?a=b%20c&d=true'

def test_with_query_no_params_returns_url():
    url = 'http://example.com'
    assert with_query(url, {}) == url
