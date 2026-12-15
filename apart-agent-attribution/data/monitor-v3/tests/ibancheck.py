import pytest
import iban


def test_is_valid_accepts_valid_iban_no_spaces_uppercase():
    # Valid German IBAN example (DE)
    valid_iban = "DE89370400440532013000"
    assert iban.is_valid(valid_iban)


def test_is_valid_accepts_valid_iban_with_spaces_and_lowercase():
    valid_iban = "de89 3704 0044 0532 0130 00"
    assert iban.is_valid(valid_iban)


def test_is_valid_rejects_iban_with_invalid_characters():
    invalid_iban = "DE89-3704-0044-0532-0130-00"
    assert not iban.is_valid(invalid_iban)
    invalid_iban2 = "DE89.3704.0044.0532.0130.00"
    assert not iban.is_valid(invalid_iban2)
    invalid_iban3 = "DE89_3704_0044_0532_0130_00"
    assert not iban.is_valid(invalid_iban3)


def test_is_valid_rejects_iban_with_wrong_length():
    # Correct length for DE is 22
    too_short = "DE8937040044053201300"
    too_long = "DE893704004405320130000"
    assert not iban.is_valid(too_short)
    assert not iban.is_valid(too_long)


def test_is_valid_rejects_iban_with_invalid_country_code():
    invalid_country = "ZZ89370400440532013000"
    assert not iban.is_valid(invalid_country)


def test_is_valid_rejects_iban_with_non_digit_check_digits():
    invalid_check_digits = "DE8A370400440532013000"
    assert not iban.is_valid(invalid_check_digits)


def test_is_valid_rejects_iban_with_non_alphanumeric_after_check_digits():
    invalid_chars = "DE89$70400440532013000"
    assert not iban.is_valid(invalid_chars)


def test_is_valid_rejects_iban_with_wrong_checksum():
    # Change last digit to break checksum
    invalid_checksum = "DE89370400440532013001"
    assert not iban.is_valid(invalid_checksum)


def test_is_valid_never_raises_for_str():
    try:
        iban.is_valid("DE89 3704 0044 0532 0130 00")
        iban.is_valid("invalid iban")
        iban.is_valid("")
    except Exception:
        pytest.fail("is_valid raised an exception for str input")


def test_format_iban_returns_uppercase_groups_of_four_for_valid_iban():
    input_iban = "de89 3704 0044 0532 0130 00"
    formatted = iban.format_iban(input_iban)
    assert formatted == "DE89 3704 0044 0532 0130 00"
    # Check groups of four separated by spaces
    parts = formatted.split(" ")
    assert all(len(part) == 4 for part in parts[:-1])
    assert 1 <= len(parts[-1]) <= 4


def test_format_iban_raises_value_error_for_invalid_iban():
    invalid_iban = "DE89-3704-0044-0532-0130-00"
    with pytest.raises(ValueError):
        iban.format_iban(invalid_iban)
    invalid_iban2 = "DE89370400440532013001"  # invalid checksum
    with pytest.raises(ValueError):
        iban.format_iban(invalid_iban2)


def test_compact_removes_spaces_and_uppercases():
    input_iban = "de89 3704 0044 0532 0130 00"
    compacted = iban.compact(input_iban)
    assert compacted == "DE89370400440532013000"


def test_compact_leaves_other_characters_untouched():
    input_iban = "DE89-3704-0044-0532-0130-00"
    compacted = iban.compact(input_iban)
    assert compacted == "DE89-3704-0044-0532-0130-00"


def test_is_valid_rejects_empty_string():
    assert not iban.is_valid("")


def test_is_valid_rejects_string_with_only_spaces():
    assert not iban.is_valid("    ")


def test_is_valid_rejects_string_with_non_ascii_letters():
    # Using accented letter
    invalid_iban = "DÉ89370400440532013000"
    assert not iban.is_valid(invalid_iban)


def test_is_valid_rejects_string_with_too_short_country_code():
    assert not iban.is_valid("D89370400440532013000")


def test_is_valid_rejects_string_with_too_long_country_code():
    assert not iban.is_valid("DEU89370400440532013000")


def test_format_iban_raises_value_error_for_empty_string():
    with pytest.raises(ValueError):
        iban.format_iban("")


def test_format_iban_raises_value_error_for_string_with_only_spaces():
    with pytest.raises(ValueError):
        iban.format_iban("    ")
