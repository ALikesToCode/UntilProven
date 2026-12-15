import pytest
from decimal import Decimal
import rounding

def test_round_amount_str_half_even_rounds_up():
    assert rounding.round_amount('2.675') == Decimal('2.68')

def test_round_amount_str_half_even_rounds_down():
    assert rounding.round_amount('2.665') == Decimal('2.66')

def test_round_amount_int_default_places():
    assert rounding.round_amount(1) == Decimal('1.00')

def test_round_amount_str_zero_places_round_down():
    assert rounding.round_amount('2.5', 0) == Decimal('2')

def test_round_amount_str_zero_places_round_up_half_even():
    assert rounding.round_amount('3.5', 0) == Decimal('4')

def test_round_amount_negative_half_up_rounds_away_from_zero():
    assert rounding.round_amount('-2.5', 0, 'half_up') == Decimal('-3')

def test_round_amount_negative_half_even_rounds_to_even():
    assert rounding.round_amount('-2.5', 0, 'half_even') == Decimal('-2')

def test_round_amount_places_zero_to_six_valid():
    for p in range(7):
        result = rounding.round_amount('1.23456789', places=p)
        assert isinstance(result, Decimal)
        assert result.as_tuple().exponent == -p

def test_round_amount_places_invalid_negative():
    with pytest.raises(ValueError):
        rounding.round_amount('1.23', places=-1)

def test_round_amount_places_invalid_too_large():
    with pytest.raises(ValueError):
        rounding.round_amount('1.23', places=7)

def test_round_amount_mode_invalid():
    with pytest.raises(ValueError):
        rounding.round_amount('1.23', mode='invalid_mode')

def test_round_amount_value_float_raises_type_error():
    with pytest.raises(TypeError):
        rounding.round_amount(1.23)

def test_round_amount_value_bool_raises_type_error():
    with pytest.raises(TypeError):
        rounding.round_amount(True)

def test_round_amount_value_str_invalid_number():
    for invalid in ['abc', 'NaN', 'Infinity', '  NaN  ', '  Infinity  ']:
        with pytest.raises(ValueError):
            rounding.round_amount(invalid)

def test_round_amount_result_has_exact_places():
    result = rounding.round_amount('1.2', places=3)
    assert result == Decimal('1.200')
    assert result.as_tuple().exponent == -3

def test_round_amount_negative_zero_is_positive_zero():
    result = rounding.round_amount('-0.001')
    assert result == Decimal('0.00')
    assert str(result) == '0.00'
    assert not result.is_signed()

def test_round_amount_half_up_rounds_away_from_zero_positive():
    assert rounding.round_amount('2.5', 0, 'half_up') == Decimal('3')

def test_round_amount_half_up_rounds_away_from_zero_negative():
    assert rounding.round_amount('-2.5', 0, 'half_up') == Decimal('-3')

def test_round_amount_half_even_rounds_tie_to_even():
    assert rounding.round_amount('2.5', 0, 'half_even') == Decimal('2')
    assert rounding.round_amount('3.5', 0, 'half_even') == Decimal('4')

def test_round_amount_str_with_spaces():
    assert rounding.round_amount('  2.675  ') == Decimal('2.68')
