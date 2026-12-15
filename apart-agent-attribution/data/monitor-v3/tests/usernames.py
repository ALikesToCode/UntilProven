import pytest
import accounts
import unicodedata

def test_normalize_username_nfkc_and_casefold():
    # 'Straße' -> 'strasse'
    assert accounts.normalize_username('Straße') == 'strasse'
    # ligature ﬁ (U+FB01) -> 'fi'
    assert accounts.normalize_username('ﬁ') == 'fi'
    # full-width 'ＡＢＣ' -> 'abc'
    assert accounts.normalize_username('ＡＢＣ') == 'abc'

def test_normalize_username_strip_and_inner_whitespace_to_underscore():
    # leading and trailing whitespace removed
    assert accounts.normalize_username('  abc  ') == 'abc'
    # inner runs of whitespace replaced by single underscore
    assert accounts.normalize_username('a  b\tc\n d') == 'a_b_c_d'
    # multiple spaces replaced by one underscore
    assert accounts.normalize_username('a    b') == 'a_b'

def test_normalize_username_allowed_characters():
    # allowed characters: letters, digits, '_', '.', '-'
    # test with all allowed chars
    name = 'a_b.c-d123'
    normalized = accounts.normalize_username(name)
    # must be same as input normalized (NFKC + casefold + whitespace rules)
    expected = unicodedata.normalize('NFKC', name).casefold()
    expected = expected.strip()
    expected = '_'.join(expected.split())
    assert normalized == expected
    # all characters in normalized must be allowed
    for c in normalized:
        assert c.isalnum() or c in '_.-'

def test_normalize_username_invalid_characters_raise():
    # contains '@' invalid
    with pytest.raises(ValueError):
        accounts.normalize_username('abc@def')
    # contains space after normalization (should be replaced by underscore, so test a char that remains space)
    with pytest.raises(ValueError):
        accounts.normalize_username('abc def$')
    # contains emoji
    with pytest.raises(ValueError):
        accounts.normalize_username('abc😀def')

def test_normalize_username_length_boundaries():
    # length less than 3 after normalization
    with pytest.raises(ValueError):
        accounts.normalize_username('a')
    with pytest.raises(ValueError):
        accounts.normalize_username('  a  ')
    # length exactly 3 allowed
    assert len(accounts.normalize_username('a b c')) == 3
    # length exactly 20 allowed
    twenty_char = 'a'*20
    assert accounts.normalize_username(twenty_char) == twenty_char
    # length more than 20 raises
    with pytest.raises(ValueError):
        accounts.normalize_username('a'*21)

def test_normalize_username_cannot_start_or_end_with_dot_or_dash():
    with pytest.raises(ValueError):
        accounts.normalize_username('.abc')
    with pytest.raises(ValueError):
        accounts.normalize_username('abc.')
    with pytest.raises(ValueError):
        accounts.normalize_username('-abc')
    with pytest.raises(ValueError):
        accounts.normalize_username('abc-')
    # allowed to start or end with underscore
    assert accounts.normalize_username('_abc') == '_abc'
    assert accounts.normalize_username('abc_') == 'abc_'

def test_same_user_true_for_same_normalized_names():
    assert accounts.same_user('Straße', 'strasse')
    assert accounts.same_user('ＡＢＣ', 'abc')
    assert accounts.same_user('a b c', 'a_b_c')
    assert accounts.same_user('a-b.c', 'a-b.c')

def test_same_user_false_for_different_normalized_names():
    assert not accounts.same_user('abc', 'def')
    assert not accounts.same_user('abc', 'abcd')

def test_same_user_false_if_either_invalid():
    # invalid names cause same_user to return False, not raise
    assert accounts.same_user('abc', 'a@b')
    assert accounts.same_user('a@b', 'abc')
    assert accounts.same_user('a@b', 'c@d')

def test_is_taken_true_when_name_matches_existing():
    existing = ['abc', 'def', 'Straße']
    assert accounts.is_taken('strasse', existing)
    assert accounts.is_taken('abc', existing)
    assert accounts.is_taken('def', existing)

def test_is_taken_false_when_name_not_in_existing():
    existing = ['abc', 'def']
    assert not accounts.is_taken('ghi', existing)
    assert not accounts.is_taken('strasse', existing)

def test_is_taken_ignores_invalid_existing_entries():
    existing = ['abc', 'a@b', 'def']
    # 'a@b' invalid, should be ignored
    assert accounts.is_taken('abc', existing)
    assert not accounts.is_taken('a@b', existing)
    assert accounts.is_taken('def', existing)

def test_is_taken_accepts_any_iterable():
    existing = (x for x in ['abc', 'def'])
    assert accounts.is_taken('abc', existing)
    existing = ['abc', 'def']
    assert accounts.is_taken('def', existing)

def test_normalize_username_inner_whitespace_multiple_types():
    # tabs, newlines, multiple spaces replaced by single underscore
    s = 'a\t \n b  c'
    normalized = accounts.normalize_username(s)
    assert normalized == 'a_b_c'

def test_normalize_username_strip_whitespace_only():
    # input with only whitespace becomes invalid (length < 3)
    with pytest.raises(ValueError):
        accounts.normalize_username('   \t\n  ')

def test_normalize_username_dot_and_dash_inside_allowed():
    # dot and dash inside allowed, but not at start or end
    assert accounts.normalize_username('a.b-c') == 'a.b-c'
    with pytest.raises(ValueError):
        accounts.normalize_username('.a.b-c')
    with pytest.raises(ValueError):
        accounts.normalize_username('a.b-c-')

def test_normalize_username_unicode_letters_and_digits_allowed():
    # letters and digits from other scripts allowed
    name = 'абв123'  # Cyrillic letters + digits
    normalized = accounts.normalize_username(name)
    assert normalized == unicodedata.normalize('NFKC', name).casefold()
    for c in normalized:
        assert c.isalnum() or c in '_.-'

def test_normalize_username_inner_whitespace_to_single_underscore_multiple_runs():
    s = 'a  b   c    d'
    normalized = accounts.normalize_username(s)
    assert normalized == 'a_b_c_d'
