import pytest
from decimal import Decimal, ROUND_HALF_UP
import cart


def test_line_total_positive_quantity():
    result = cart.line_total(3, Decimal('1.23'))
    expected = (Decimal('1.23') * 3).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    assert result == expected


def test_line_total_rounding_half_up_down():
    # 3 * 0.333 = 0.999 -> rounds to 1.00
    result = cart.line_total(3, Decimal('0.333'))
    assert result == Decimal('1.00')
    # 3 * 0.335 = 1.005 -> rounds to 1.01
    result = cart.line_total(3, Decimal('0.335'))
    assert result == Decimal('1.01')


def test_line_total_rounding_half_up_up():
    # 1 * 0.005 rounds to 0.01
    result = cart.line_total(1, Decimal('0.005'))
    assert result == Decimal('0.01')


def test_line_total_quantity_zero_raises():
    with pytest.raises(ValueError):
        cart.line_total(0, Decimal('1.00'))


def test_line_total_quantity_negative_raises():
    with pytest.raises(ValueError):
        cart.line_total(-1, Decimal('1.00'))


def test_line_total_quantity_bool_true_raises():
    with pytest.raises(ValueError):
        cart.line_total(True, Decimal('1.00'))


def test_line_total_quantity_bool_false_raises():
    with pytest.raises(ValueError):
        cart.line_total(False, Decimal('1.00'))


def test_line_total_quantity_float_raises():
    with pytest.raises(ValueError):
        cart.line_total(1.0, Decimal('1.00'))


def test_line_total_quantity_string_raises():
    with pytest.raises(ValueError):
        cart.line_total("1", Decimal('1.00'))


def test_line_total_quantity_none_raises():
    with pytest.raises(ValueError):
        cart.line_total(None, Decimal('1.00'))


def test_line_total_unit_price_decimal():
    result = cart.line_total(2, Decimal('2.50'))
    expected = (Decimal('2.50') * 2).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    assert result == expected


def test_line_total_unit_price_zero():
    result = cart.line_total(5, Decimal('0.00'))
    assert result == Decimal('0.00')


def test_line_total_unit_price_negative():
    result = cart.line_total(2, Decimal('-1.25'))
    expected = (Decimal('-1.25') * 2).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    assert result == expected


def test_cart_total_sums_lines_correctly():
    lines = [(2, Decimal('1.25')), (3, Decimal('0.50'))]
    expected = sum((cart.line_total(qty, price) for qty, price in lines), Decimal(0))
    result = cart.cart_total(lines)
    assert result == expected


def test_cart_total_empty_lines_returns_zero():
    assert cart.cart_total([]) == Decimal(0)


def test_cart_total_with_one_line():
    lines = [(1, Decimal('3.33'))]
    expected = cart.line_total(1, Decimal('3.33'))
    assert cart.cart_total(lines) == expected


def test_line_total_quantity_large_number():
    qty = 10**6
    unit_price = Decimal('0.01')
    expected = (unit_price * qty).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    assert cart.line_total(qty, unit_price) == expected


def test_line_total_quantity_is_int_subclass():
    class MyInt(int):
        pass
    qty = MyInt(2)
    unit_price = Decimal('1.00')
    expected = (unit_price * qty).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    assert cart.line_total(qty, unit_price) == expected


def test_line_total_quantity_float_int_value_raises():
    with pytest.raises(ValueError):
        cart.line_total(2.0, Decimal('1.00'))
