import pytest
import rle


def test_encode_empty():
    assert rle.encode('') == ''


def test_decode_empty():
    assert rle.decode('') == ''


def test_encode_single_chars_no_digits():
    assert rle.encode('abc') == 'abc'


def test_encode_simple_runs():
    assert rle.encode('aaabcc') == '3ab2c'


def test_encode_long_run():
    assert rle.encode('aaaaaaaaaaaa') == '12a'


def test_encode_digits_escaped():
    assert rle.encode('a111') == 'a3\\1'


def test_encode_backslash_escaped():
    assert rle.encode('a\\b') == 'a\\\b'


def test_encode_digit_single():
    assert rle.encode('1') == '\\1'


def test_encode_backslash_single():
    assert rle.encode('\\') == '\\\\'


def test_decode_simple_runs():
    assert rle.decode('3ab2c') == 'aaabcc'


def test_decode_long_run():
    assert rle.decode('12a') == 'aaaaaaaaaaaa'


def test_decode_escaped_digit():
    assert rle.decode('a3\\1') == 'a111'


def test_decode_escaped_backslash():
    assert rle.decode('a\\\\b') == 'a\\b'


def test_decode_single_chars_no_runs():
    assert rle.decode('abc') == 'abc'


def test_decode_raises_leading_zero():
    with pytest.raises(ValueError):
        rle.decode('01a')


def test_decode_raises_run_length_one():
    with pytest.raises(ValueError):
        rle.decode('1a')


def test_decode_raises_run_length_zero():
    with pytest.raises(ValueError):
        rle.decode('0a')


def test_decode_raises_run_length_at_end():
    with pytest.raises(ValueError):
        rle.decode('3')


def test_decode_raises_backslash_at_end():
    with pytest.raises(ValueError):
        rle.decode('a3\\')


def test_decode_raises_backslash_invalid_escape():
    with pytest.raises(ValueError):
        rle.decode('a3\\x')


def test_encode_decode_roundtrip_ascii():
    for s in ['', 'a', 'aa', 'aaa', 'abc', 'a111', '12a', '\\1\\2', 'a\\b\\c', '111222333']:
        assert rle.decode(rle.encode(s)) == s
