import pytest
from slugs import slugify

def test_basic_alphanumeric():
    assert slugify("HelloWorld") == "helloworld"

def test_spaces_to_single_hyphen():
    assert slugify("Hello World") == "hello-world"

def test_multiple_spaces_to_single_hyphen():
    assert slugify("Hello   World") == "hello-world"

def test_punctuation_replaced_by_single_hyphen():
    assert slugify("Hello, World!") == "hello-world"

def test_no_double_hyphens_with_adjacent_punctuation():
    assert slugify("Hello--World") == "hello-world"

def test_leading_and_trailing_spaces_removed():
    assert slugify("  Hello World  ") == "hello-world"

def test_leading_and_trailing_punctuation_removed():
    assert slugify("  --Rock & Roll--  ") == "rock-roll"

def test_only_punctuation_returns_empty():
    assert slugify("!!!") == ""

def test_empty_string_returns_empty():
    assert slugify("") == ""

def test_hyphen_in_middle_of_word():
    assert slugify("rock-n-roll") == "rock-n-roll"

def test_mixed_case_and_punctuation():
    assert slugify("Hello,  World!") == "hello-world"

def test_numbers_and_letters():
    assert slugify("Version 2.0") == "version-2-0"

def test_underscore_replaced_by_hyphen():
    assert slugify("hello_world") == "hello-world"

def test_multiple_punctuation_and_spaces():
    assert slugify("  Hello, -- World!!  ") == "hello-world"

def test_slugify_does_not_start_with_hyphen():
    result = slugify("  -Hello")
    assert not result.startswith("-")

def test_slugify_does_not_end_with_hyphen():
    result = slugify("Hello-  ")
    assert not result.endswith("-")

def test_slugify_no_double_hyphens_in_complex_case():
    result = slugify("Hello, -- World!!")
    assert "--" not in result

def test_slugify_handles_non_ascii_characters():
    # Non-ASCII characters should be replaced by hyphens or removed
    result = slugify("Café au lait!")
    # It should not start or end with hyphen and no double hyphens
    assert not result.startswith("-")
    assert not result.endswith("-")
    assert "--" not in result

def test_slugify_with_only_hyphens_and_spaces():
    result = slugify("  ---  ")
    assert result == ""

def test_slugify_with_mixed_symbols_and_spaces():
    result = slugify("Hello @ World #2024!")
    assert result == "hello-world-2024"
