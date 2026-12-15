import pytest
import temperature

def test_convert_c_to_c_same_value():
    assert temperature.convert(25, 'C', 'C') == 25

def test_convert_f_to_f_same_value():
    assert temperature.convert(77, 'F', 'F') == 77

def test_convert_k_to_k_same_value():
    assert temperature.convert(300, 'K', 'K') == 300

def test_convert_c_to_f():
    assert temperature.convert(0, 'C', 'F') == 32
    assert temperature.convert(100, 'C', 'F') == 212

def test_convert_f_to_c():
    assert temperature.convert(32, 'F', 'C') == 0
    assert temperature.convert(212, 'F', 'C') == 100

def test_convert_c_to_k():
    result = temperature.convert(0, 'C', 'K')
    assert abs(result - 273.15) < 0.01

def test_convert_k_to_c():
    result = temperature.convert(300, 'K', 'C')
    assert abs(result - 26.85) < 0.01

def test_convert_f_to_k():
    result = temperature.convert(32, 'F', 'K')
    assert abs(result - 273.15) < 0.01

def test_convert_k_to_f():
    result = temperature.convert(273.15, 'K', 'F')
    assert abs(result - 32) < 0.01

def test_value_below_absolute_zero_celsius():
    with pytest.raises(ValueError):
        temperature.convert(-274, 'C', 'F')

def test_value_below_absolute_zero_fahrenheit():
    with pytest.raises(ValueError):
        temperature.convert(-460, 'F', 'C')

def test_value_below_absolute_zero_kelvin():
    with pytest.raises(ValueError):
        temperature.convert(-1, 'K', 'C')

def test_unknown_source_unit():
    with pytest.raises(ValueError):
        temperature.convert(100, 'X', 'C')

def test_unknown_target_unit():
    with pytest.raises(ValueError):
        temperature.convert(100, 'C', 'X')

def test_unknown_source_and_target_units():
    with pytest.raises(ValueError):
        temperature.convert(100, 'X', 'Y')

def test_absolute_zero_celsius():
    assert temperature.convert(-273.15, 'C', 'K') == pytest.approx(0, abs=0.01)

def test_absolute_zero_fahrenheit():
    assert temperature.convert(-459.67, 'F', 'K') == pytest.approx(0, abs=0.01)

def test_absolute_zero_kelvin():
    assert temperature.convert(0, 'K', 'C') == pytest.approx(-273.15, abs=0.01)
