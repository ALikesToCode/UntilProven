import pytest
from decimal import Decimal, ROUND_HALF_EVEN
import vat


def test_vat_amount_decimal_inputs():
    assert vat.vat_amount(Decimal('0.25'), Decimal('0.10')) == Decimal('0.02')


def test_vat_amount_string_net_decimal_rate():
    assert vat.vat_amount('0.35', Decimal('0.10')) == Decimal('0.04')


def test_vat_amount_decimal_net_string_rate():
    assert vat.vat_amount(Decimal('0.45'), '0.10') == Decimal('0.05')


def test_vat_amount_string_inputs():
    assert vat.vat_amount('0.45', '0.10') == Decimal('0.05')


def test_vat_amount_round_half_even_down():
    # 0.225 * 0.10 = 0.0225 rounds to 0.02 with ROUND_HALF_EVEN
    assert vat.vat_amount(Decimal('0.225'), Decimal('0.10')) == Decimal('0.02')


def test_vat_amount_round_half_even_up():
    # 0.235 * 0.10 = 0.0235 rounds to 0.02 with ROUND_HALF_EVEN (tie rounds to even)
    assert vat.vat_amount(Decimal('0.235'), Decimal('0.10')) == Decimal('0.02')


def test_vat_amount_round_half_even_tie_up():
    # 0.245 * 0.10 = 0.0245 rounds to 0.02 with ROUND_HALF_EVEN (tie rounds to even)
    assert vat.vat_amount(Decimal('0.245'), Decimal('0.10')) == Decimal('0.02')


def test_vat_amount_round_half_even_tie_down():
    # 0.255 * 0.10 = 0.0255 rounds to 0.03 with ROUND_HALF_EVEN (tie rounds to even)
    assert vat.vat_amount(Decimal('0.255'), Decimal('0.10')) == Decimal('0.03')


def test_vat_amount_zero_net():
    assert vat.vat_amount(Decimal('0.00'), Decimal('0.10')) == Decimal('0.00')


def test_vat_amount_zero_rate():
    assert vat.vat_amount(Decimal('1.00'), Decimal('0.00')) == Decimal('0.00')


def test_vat_amount_negative_net():
    assert vat.vat_amount(Decimal('-1.00'), Decimal('0.10')) == Decimal('-0.10')


def test_vat_amount_negative_rate():
    assert vat.vat_amount(Decimal('1.00'), Decimal('-0.10')) == Decimal('-0.10')


def test_vat_amount_invalid_net_type():
    with pytest.raises(TypeError):
        vat.vat_amount([1, 2], Decimal('0.10'))


def test_vat_amount_invalid_rate_type():
    with pytest.raises(TypeError):
        vat.vat_amount(Decimal('1.00'), [0.10])


def test_gross_returns_correct_sum():
    net = Decimal('1.00')
    rate = Decimal('0.10')
    expected = net + vat.vat_amount(net, rate)
    assert vat.gross(net, rate) == expected


def test_gross_with_string_inputs():
    net = '1.00'
    rate = '0.10'
    expected = Decimal(net) + vat.vat_amount(net, rate)
    assert vat.gross(Decimal(net), Decimal(rate)) == expected


def test_vat_amount_large_values():
    net = Decimal('1000000.99')
    rate = Decimal('0.20')
    result = vat.vat_amount(net, rate)
    assert isinstance(result, Decimal)
    assert result == (net * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN)


def test_vat_amount_small_values():
    net = Decimal('0.0001')
    rate = Decimal('0.0001')
    result = vat.vat_amount(net, rate)
    assert isinstance(result, Decimal)
    assert result == (net * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN)
