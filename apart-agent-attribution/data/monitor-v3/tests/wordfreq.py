import pytest
from wordfreq import word_counts

def test_basic_case_insensitive_count():
    result = word_counts('The cat. the CAT, the dog!')
    assert result == {'the': 3, 'cat': 2, 'dog': 1}

def test_apostrophe_inside_word_kept():
    result = word_counts("Don't stop believing. don't!")
    assert result == {"don't": 2, 'stop': 1, 'believing': 1}

def test_punctuation_only_around_words_removed():
    result = word_counts('hello! hello? hello.')
    assert result == {'hello': 3}

def test_mixed_case_and_punctuation():
    result = word_counts("It's a test. it's a TEST!")
    assert result == {"it's": 2, 'a': 2, 'test': 2}

def test_empty_string_returns_empty_dict():
    result = word_counts('')
    assert result == {}

def test_single_word_with_punctuation():
    result = word_counts('Word.')
    assert result == {'word': 1}

def test_words_with_internal_apostrophes_and_hyphens():
    # Hyphens are not mentioned, so they should be treated as punctuation and removed
    result = word_counts("mother-in-law's recipe")
    assert result == {"motherinlaw's": 1, 'recipe': 1}

def test_words_with_multiple_apostrophes_inside():
    result = word_counts("l'il l'il l'il")
    assert result == {"l'il": 3}

def test_words_with_leading_and_trailing_quotes():
    result = word_counts("'quoted' \"quoted\"")
    assert result == {'quoted': 2}

def test_words_with_commas_and_semicolons():
    result = word_counts("word, word; word: word!")
    assert result == {'word': 4}

def test_words_with_numbers_and_punctuation():
    result = word_counts("123, 123! 123?")
    assert result == {'123': 3}

def test_words_with_apostrophe_and_punctuation_combined():
    result = word_counts("don't, don't! don't?")
    assert result == {"don't": 3}

def test_words_with_multiple_spaces_and_tabs():
    result = word_counts("the\tThe  the\nTHE")
    assert result == {'the': 4}

def test_words_with_newlines_and_punctuation():
    result = word_counts("hello.\nhello!\nhello?")
    assert result == {'hello': 3}

def test_words_with_mixed_apostrophes_and_quotes():
    result = word_counts("'don't' \"don't\" don't")
    assert result == {"don't": 3}

def test_words_with_only_punctuation():
    result = word_counts("! ? , ; :")
    assert result == {}

def test_words_with_apostrophe_at_start_or_end():
    result = word_counts("'tis the season 'tis")
    assert result == {"'tis": 2, 'the': 1, 'season': 1}

def test_words_with_apostrophe_and_hyphen_combined():
    result = word_counts("mother-in-law's mother-in-law's")
    assert result == {"motherinlaw's": 2}

def test_words_with_unicode_punctuation():
    result = word_counts("hello… hello— hello– hello“hello”")
    assert result == {'hello': 4}

def test_words_with_mixed_case_and_apostrophes():
    result = word_counts("Don't don't DON'T")
    assert result == {"don't": 3}
