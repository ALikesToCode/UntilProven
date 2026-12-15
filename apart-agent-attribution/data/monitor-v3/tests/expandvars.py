import pytest
import expand

def test_simple_dollar_name_found():
    assert expand.expand("Hello $USER!", {"USER": "Alice"}) == "Hello Alice!"

def test_simple_dollar_name_missing_raises_keyerror():
    with pytest.raises(KeyError) as e:
        expand.expand("Hello $USER!", {})
    assert "USER" in str(e.value)

def test_braced_name_found():
    assert expand.expand("Hello ${USER}!", {"USER": "Bob"}) == "Hello Bob!"

def test_braced_name_missing_raises_keyerror():
    with pytest.raises(KeyError) as e:
        expand.expand("Hello ${USER}!", {})
    assert "USER" in str(e.value)

def test_braced_name_with_default_when_missing():
    assert expand.expand("Hello ${USER:-guest}!", {}) == "Hello guest!"

def test_braced_name_with_default_when_empty_string():
    assert expand.expand("Hello ${USER:-guest}!", {"USER": ""}) == "Hello guest!"

def test_braced_name_with_default_when_present_nonempty():
    assert expand.expand("Hello ${USER:-guest}!", {"USER": "Eve"}) == "Hello Eve!"

def test_braced_name_with_dash_default_when_missing():
    assert expand.expand("Hello ${USER-guest}!", {}) == "Hello guest!"

def test_braced_name_with_dash_default_when_empty_string():
    assert expand.expand("Hello ${USER-guest}!", {"USER": ""}) == "Hello "

def test_braced_name_with_dash_default_when_present_nonempty():
    assert expand.expand("Hello ${USER-guest}!", {"USER": "Eve"}) == "Hello Eve!"

def test_literal_dollar_dollar():
    assert expand.expand("Cost is $$5", {}) == "Cost is $5"

def test_dollar_followed_by_digit_stays():
    assert expand.expand("Value $9 is literal", {}) == "Value $9 is literal"

def test_dollar_followed_by_space_stays():
    assert expand.expand("Price is $ 5", {}) == "Price is $ 5"

def test_dollar_followed_by_non_ascii_letter_stays():
    assert expand.expand("Currency is $€", {}) == "Currency is $€"

def test_dollar_at_end_of_text_stays():
    assert expand.expand("End with dollar$", {}) == "End with dollar$"

def test_unterminated_brace_raises_valueerror():
    with pytest.raises(ValueError):
        expand.expand("Hello ${USER", {"USER": "Alice"})

def test_invalid_name_in_braces_raises_valueerror():
    with pytest.raises(ValueError):
        expand.expand("Hello ${9USER}", {"9USER": "Alice"})

def test_invalid_suffix_in_braces_raises_valueerror():
    with pytest.raises(ValueError):
        expand.expand("Hello ${USER?default}", {"USER": "Alice"})

def test_default_cannot_contain_closing_brace():
    with pytest.raises(ValueError):
        expand.expand("Hello ${USER:-def}ault}", {"USER": ""})

def test_names_returns_all_variable_names_sorted():
    text = "Hello $A and ${B} and ${C:-x} and ${D-d}"
    assert expand.names(text) == ["A", "B", "C", "D"]

def test_expand_does_not_expand_replacement_again():
    env = {"A": "$B", "B": "value"}
    assert expand.expand("$A", env) == "$B"
