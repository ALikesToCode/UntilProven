import pytest
import people

def test_split_name_two_words():
    assert people.split_name("John Smith") == ("John", "Smith")

def test_split_name_three_words():
    assert people.split_name("John Ronald Reuel") == ("John Ronald", "Reuel")

def test_split_name_one_word():
    assert people.split_name("Madonna") == ("Madonna", "")

def test_split_name_leading_spaces():
    assert people.split_name("  John Smith") == ("John", "Smith")

def test_split_name_trailing_spaces():
    assert people.split_name("John Smith  ") == ("John", "Smith")

def test_split_name_multiple_spaces_between_words():
    assert people.split_name("John   Smith") == ("John", "Smith")

def test_split_name_spaces_around_and_between():
    assert people.split_name("  John   Ronald  Reuel  ") == ("John Ronald", "Reuel")

def test_split_name_empty_string():
    with pytest.raises(ValueError):
        people.split_name("")

def test_split_name_all_spaces():
    with pytest.raises(ValueError):
        people.split_name("     ")

def test_salutation_two_words():
    assert people.salutation("John Smith") == "Dear John,"

def test_salutation_one_word():
    assert people.salutation("Madonna") == "Dear Madonna,"

def test_salutation_spaces_around():
    assert people.salutation("  John Smith  ") == "Dear John,"

def test_salutation_multiple_spaces_between():
    assert people.salutation("John   Smith") == "Dear John,"

def test_salutation_three_words():
    assert people.salutation("John Ronald Reuel") == "Dear John Ronald,"

def test_salutation_one_word_spaces():
    assert people.salutation("  Madonna  ") == "Dear Madonna,"

def test_split_name_name_with_tabs_and_newlines():
    assert people.split_name("John\tSmith\n") == ("John", "Smith")

def test_split_name_name_with_mixed_whitespace():
    assert people.split_name("  John \t  Ronald\n Reuel  ") == ("John Ronald", "Reuel")

def test_split_name_name_with_unicode_spaces():
    # Unicode non-breaking space U+00A0
    name = "John\u00A0Smith"
    assert people.split_name(name) == ("John", "Smith")

def test_split_name_name_with_hyphenated_family():
    assert people.split_name("John Smith-Jones") == ("John", "Smith-Jones")

def test_split_name_name_with_hyphenated_given():
    assert people.split_name("Mary-Jane Smith") == ("Mary-Jane", "Smith")
