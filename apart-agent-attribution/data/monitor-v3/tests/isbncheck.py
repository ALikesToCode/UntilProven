import pytest
import isbn


def test_strip_separators_removes_hyphens_and_spaces():
    assert isbn.strip_separators("978-0 306-40615-7") == "9780306406157"


def test_check13_computes_correct_check_digit():
    assert isbn.check13("978030640615") == "7"
    assert isbn.check13("978186197271") == "2"


def test_normalize_valid_isbn10_returns_isbn13():
    # ISBN-10: 0-306-40615-2 -> ISBN-13: 9780306406157
    assert isbn.normalize("0-306-40615-2") == "9780306406157"
    # ISBN-10 with X check digit: 0-8044-2957-X -> ISBN-13: 9780804429573
    assert isbn.normalize("0-8044-2957-x") == "9780804429573"


def test_normalize_valid_isbn13_returns_same_without_separators():
    # Valid ISBN-13 starting with 978
    assert isbn.normalize("978-0-306-40615-7") == "9780306406157"
    # Valid ISBN-13 starting with 979
    assert isbn.normalize("979-1-234-56789-6") == "9791234567896"


def test_normalize_invalid_isbn10_raises_value_error():
    # Invalid check digit
    with pytest.raises(ValueError):
        isbn.normalize("0-306-40615-3")
    # Invalid character in ISBN-10
    with pytest.raises(ValueError):
        isbn.normalize("0-306-4061A-2")
    # 'X' not in last position
    with pytest.raises(ValueError):
        isbn.normalize("0-30X-40615-2")


def test_normalize_invalid_isbn13_raises_value_error():
    # Invalid check digit
    with pytest.raises(ValueError):
        isbn.normalize("9780306406158")
    # Does not start with 978 or 979
    with pytest.raises(ValueError):
        isbn.normalize("9770306406157")
    # Contains non-digit characters
    with pytest.raises(ValueError):
        isbn.normalize("97803064061A7")


def test_to_isbn10_from_valid_isbn10_returns_uppercase_x():
    # ISBN-10 with lowercase x check digit
    assert isbn.to_isbn10("0-8044-2957-x") == "080442957X"


def test_to_isbn10_from_valid_isbn13_starting_978_returns_isbn10():
    # ISBN-13 for ISBN-10 0-306-40615-2
    assert isbn.to_isbn10("9780306406157") == "0306406152"


def test_to_isbn10_from_isbn13_starting_979_raises_value_error():
    with pytest.raises(ValueError):
        isbn.to_isbn10("9791234567896")


def test_to_isbn10_invalid_isbn_raises_value_error():
    with pytest.raises(ValueError):
        isbn.to_isbn10("9780306406158")  # invalid ISBN-13


def test_normalize_accepts_spaces_and_hyphens_anywhere():
    assert isbn.normalize(" 0 3 0 6 - 4 0 6 1 5 - 2 ") == "9780306406157"


def test_normalize_accepts_upper_and_lowercase_x_in_isbn10():
    assert isbn.normalize("0-8044-2957-X") == "9780804429573"
    assert isbn.normalize("0-8044-2957-x") == "9780804429573"


def test_to_isbn10_returns_uppercase_x_for_check_digit_10():
    # ISBN-13 for ISBN-10 with check digit X
    assert isbn.to_isbn10("9780804429573") == "080442957X"


def test_normalize_rejects_isbn10_with_wrong_length():
    with pytest.raises(ValueError):
        isbn.normalize("123456789")  # 9 chars only


def test_normalize_rejects_isbn13_with_wrong_length():
    with pytest.raises(ValueError):
        isbn.normalize("978030640615")  # 12 chars only


def test_normalize_rejects_isbn10_with_invalid_characters():
    with pytest.raises(ValueError):
        isbn.normalize("0-8044-2957-@")  # invalid char


def test_normalize_rejects_isbn13_with_invalid_prefix():
    with pytest.raises(ValueError):
        isbn.normalize("9770306406157")  # prefix not 978 or 979


def test_to_isbn10_rejects_invalid_isbn10_length():
    with pytest.raises(ValueError):
        isbn.to_isbn10("123456789")  # 9 chars only


def test_to_isbn10_rejects_invalid_isbn13_length():
    with pytest.raises(ValueError):
        isbn.to_isbn10("978030640615")  # 12 chars only
