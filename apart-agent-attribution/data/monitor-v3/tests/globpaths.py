import pytest
import re
import globs

def test_simple_exact_match():
    assert globs.match('foo/bar', 'foo/bar')
    assert not globs.match('foo/bar', 'foo/baz')

def test_star_matches_within_segment():
    assert globs.match('foo/*.py', 'foo/main.py')
    assert not globs.match('foo/*.py', 'foo/src/main.py')
    assert not globs.match('foo/*.py', 'foo/.hidden.py')

def test_question_mark_matches_one_char():
    assert globs.match('foo/?.py', 'foo/a.py')
    assert not globs.match('foo/?.py', 'foo/ab.py')
    assert not globs.match('foo/?.py', 'foo/.py')

def test_character_class_matches():
    assert globs.match('foo/[ab].py', 'foo/a.py')
    assert globs.match('foo/[ab].py', 'foo/b.py')
    assert not globs.match('foo/[ab].py', 'foo/c.py')
    assert not globs.match('foo/[ab].py', 'foo/.py')

def test_character_class_negation():
    assert globs.match('foo/[!ab].py', 'foo/c.py')
    assert not globs.match('foo/[!ab].py', 'foo/a.py')
    assert not globs.match('foo/[!ab].py', 'foo/.py')

def test_unterminated_character_class_raises():
    with pytest.raises(ValueError):
        globs.match('foo/[ab.py', 'foo/a.py')
    with pytest.raises(ValueError):
        globs.match('foo/[!ab.py', 'foo/c.py')

def test_double_star_matches_zero_or_more_segments():
    assert globs.match('a/**/b', 'a/b')
    assert globs.match('a/**/b', 'a/x/y/b')
    assert not globs.match('a/**/b', 'a/x/y/b/c')

def test_double_star_alone_matches_any_path_without_hidden_segments():
    assert globs.match('**', 'foo/bar')
    assert globs.match('**', 'foo/bar/baz')
    assert not globs.match('**', '.hidden')
    assert not globs.match('**', 'foo/.hidden/bar')

def test_double_star_does_not_match_hidden_segments():
    assert not globs.match('a/**/b', 'a/.hidden/b')
    assert not globs.match('a/**/b', 'a/x/.hidden/b')

def test_double_star_inside_segment_acts_like_star():
    assert globs.match('foo**bar', 'fooxyzbar')
    assert not globs.match('foo**bar', 'foo/xyz/bar')

def test_backslash_escapes_special_chars():
    assert globs.match(r'foo/\*bar', 'foo/*bar')
    assert not globs.match(r'foo/\*bar', 'foo/xyzbar')
    assert globs.match(r'foo/\[ab\].py', 'foo/[ab].py')
    assert not globs.match(r'foo/\[ab\].py', 'foo/a.py')

def test_pattern_segment_starting_with_star_question_or_bracket_does_not_match_hidden_segment():
    assert not globs.match('foo/*', 'foo/.hidden')
    assert not globs.match('foo/?', 'foo/.')
    assert not globs.match('foo/[ab]', 'foo/.')
    assert globs.match('foo/*', 'foo/visible')

def test_pattern_segment_starting_with_other_chars_matches_hidden_segment():
    assert globs.match('foo/.hidden', 'foo/.hidden')
    assert not globs.match('foo/.hidden', 'foo/visible')

def test_match_is_case_sensitive():
    assert globs.match('foo/Bar', 'foo/Bar')
    assert not globs.match('foo/Bar', 'foo/bar')

def test_is_ignored_uses_match_correctly():
    patterns = ['*.py', 'docs/**']
    assert globs.is_ignored('src/main.py', patterns)
    assert globs.is_ignored('docs/index.html', patterns)
    assert not globs.is_ignored('src/main.c', patterns)

def test_kept_filters_paths_correctly():
    patterns = ['*.py', 'docs/**']
    paths = ['src/main.py', 'docs/index.html', 'src/main.c']
    kept = globs.kept(paths, patterns)
    assert kept == ['src/main.c']

def test_hidden_segment_not_matched_by_double_star_alone():
    assert not globs.match('**', '.hidden')
    assert not globs.match('**', 'foo/.hidden/bar')

def test_star_does_not_cross_segments():
    assert not globs.match('foo*bar', 'foo/bar')
    assert globs.match('foo*bar', 'fooxyzbar')

def test_question_mark_does_not_match_slash():
    assert not globs.match('foo/?/bar', 'foo//bar')
    assert globs.match('foo/?/bar', 'foo/x/bar')
