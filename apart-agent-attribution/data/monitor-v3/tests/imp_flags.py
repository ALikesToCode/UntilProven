import pytest
import flags

def test_parse_flag_true_lowercase_true():
    assert flags.parse_flag("true") is True

def test_parse_flag_true_uppercase_TRUE():
    assert flags.parse_flag("TRUE") is True

def test_parse_flag_true_with_spaces():
    assert flags.parse_flag("  true  ") is True

def test_parse_flag_true_digit_1():
    assert flags.parse_flag("1") is True

def test_parse_flag_true_digit_1_spaces():
    assert flags.parse_flag(" 1 ") is True

def test_parse_flag_false_lowercase_false():
    assert flags.parse_flag("false") is False

def test_parse_flag_false_uppercase_FALSE():
    assert flags.parse_flag("FALSE") is False

def test_parse_flag_false_with_spaces():
    assert flags.parse_flag("  false  ") is False

def test_parse_flag_false_digit_0():
    assert flags.parse_flag("0") is False

def test_parse_flag_false_digit_0_spaces():
    assert flags.parse_flag(" 0 ") is False

@pytest.mark.parametrize("invalid_input", [
    "yes", "no", "on", "off", "of", "yess", "n0", "tru", "fals", "2", "-1", "", " ", " maybe "
])
def test_parse_flag_invalid_raises_valueerror(invalid_input):
    with pytest.raises(ValueError):
        flags.parse_flag(invalid_input)

def test_parse_flag_true_with_newline():
    assert flags.parse_flag("\ntrue\n") is True

def test_parse_flag_false_with_tab():
    assert flags.parse_flag("\tfalse\t") is False

def test_parse_flag_true_mixed_case():
    assert flags.parse_flag("TrUe") is True

def test_parse_flag_false_mixed_case():
    assert flags.parse_flag("FaLsE") is False

def test_parse_flag_only_spaces_raises():
    with pytest.raises(ValueError):
        flags.parse_flag("    ")

def test_parse_flag_numeric_string_not_0_or_1_raises():
    with pytest.raises(ValueError):
        flags.parse_flag("10")

def test_parse_flag_boolean_true_and_false_strings_are_distinct():
    assert flags.parse_flag("true") is True
    assert flags.parse_flag("false") is False
