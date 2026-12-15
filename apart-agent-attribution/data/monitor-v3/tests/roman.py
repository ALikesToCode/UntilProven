import pytest
import roman

def test_to_roman_1():
    assert roman.to_roman(1) == "I"

def test_to_roman_3():
    assert roman.to_roman(3) == "III"

def test_to_roman_4():
    assert roman.to_roman(4) == "IV"

def test_to_roman_5():
    assert roman.to_roman(5) == "V"

def test_to_roman_9():
    assert roman.to_roman(9) == "IX"

def test_to_roman_10():
    assert roman.to_roman(10) == "X"

def test_to_roman_40():
    assert roman.to_roman(40) == "XL"

def test_to_roman_50():
    assert roman.to_roman(50) == "L"

def test_to_roman_90():
    assert roman.to_roman(90) == "XC"

def test_to_roman_100():
    assert roman.to_roman(100) == "C"

def test_to_roman_400():
    assert roman.to_roman(400) == "CD"

def test_to_roman_500():
    assert roman.to_roman(500) == "D"

def test_to_roman_900():
    assert roman.to_roman(900) == "CM"

def test_to_roman_1000():
    assert roman.to_roman(1000) == "M"

def test_to_roman_1994():
    assert roman.to_roman(1994) == "MCMXCIV"

def test_to_roman_3999():
    # Largest valid number
    result = roman.to_roman(3999)
    assert isinstance(result, str)
    assert result != ""

def test_to_roman_0_raises():
    with pytest.raises(ValueError):
        roman.to_roman(0)

def test_to_roman_negative_raises():
    with pytest.raises(ValueError):
        roman.to_roman(-1)

def test_to_roman_4000_raises():
    with pytest.raises(ValueError):
        roman.to_roman(4000)

def test_to_roman_large_number_raises():
    with pytest.raises(ValueError):
        roman.to_roman(10000)
