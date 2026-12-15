import pytest
from decimal import Decimal, ROUND_HALF_UP
import lots

def test_buy_valid_adds_lot():
    h = lots.Holdings()
    h.buy(10, Decimal('5.00'))
    assert h.lots == [[10, Decimal('5.00')]]

def test_buy_quantity_zero_raises():
    h = lots.Holdings()
    with pytest.raises(ValueError):
        h.buy(0, Decimal('5.00'))

def test_buy_quantity_negative_raises():
    h = lots.Holdings()
    with pytest.raises(ValueError):
        h.buy(-1, Decimal('5.00'))

def test_buy_quantity_bool_raises():
    h = lots.Holdings()
    with pytest.raises(ValueError):
        h.buy(True, Decimal('5.00'))

def test_buy_price_zero_raises():
    h = lots.Holdings()
    with pytest.raises(ValueError):
        h.buy(10, Decimal('0'))

def test_buy_price_negative_raises():
    h = lots.Holdings()
    with pytest.raises(ValueError):
        h.buy(10, Decimal('-1.00'))

def test_buy_price_int_raises():
    h = lots.Holdings()
    with pytest.raises(ValueError):
        h.buy(10, 5)

def test_buy_price_float_raises():
    h = lots.Holdings()
    with pytest.raises(ValueError):
        h.buy(10, 5.0)

def test_shares_returns_sum_of_quantities():
    h = lots.Holdings()
    h.buy(3, Decimal('1.00'))
    h.buy(7, Decimal('2.00'))
    assert h.shares() == 10

def test_sell_quantity_not_int_raises():
    h = lots.Holdings()
    h.buy(5, Decimal('1.00'))
    with pytest.raises(ValueError):
        h.sell(2.5)

def test_sell_quantity_zero_raises():
    h = lots.Holdings()
    h.buy(5, Decimal('1.00'))
    with pytest.raises(ValueError):
        h.sell(0)

def test_sell_quantity_negative_raises():
    h = lots.Holdings()
    h.buy(5, Decimal('1.00'))
    with pytest.raises(ValueError):
        h.sell(-1)

def test_sell_more_than_held_raises_and_no_change():
    h = lots.Holdings()
    h.buy(5, Decimal('1.00'))
    with pytest.raises(ValueError):
        h.sell(6)
    assert h.shares() == 5
    assert h.lots == [[5, Decimal('1.00')]]

def test_sell_from_oldest_lot_first():
    h = lots.Holdings()
    h.buy(5, Decimal('1.00'))
    h.buy(10, Decimal('2.00'))
    cost = h.sell(7)
    # 5 shares at 1.00 + 2 shares at 2.00 = 5*1 + 2*2 = 9
    assert cost == Decimal('9.00')
    assert h.shares() == 8
    assert h.lots == [[8, Decimal('2.00')]]

def test_sell_exact_lot_quantity_removes_lot():
    h = lots.Holdings()
    h.buy(5, Decimal('1.00'))
    cost = h.sell(5)
    assert cost == Decimal('5.00')
    assert h.shares() == 0
    assert h.lots == []

def test_sell_partial_lot_reduces_quantity():
    h = lots.Holdings()
    h.buy(5, Decimal('1.00'))
    cost = h.sell(3)
    assert cost == Decimal('3.00')
    assert h.shares() == 2
    assert h.lots == [[2, Decimal('1.00')]]

def test_average_cost_no_shares_returns_zero():
    h = lots.Holdings()
    assert h.average_cost() == Decimal('0.00')

def test_average_cost_correct_rounding():
    h = lots.Holdings()
    h.buy(3, Decimal('1.005'))
    h.buy(2, Decimal('2.005'))
    # total cost = 3*1.005 + 2*2.005 = 3.015 + 4.01 = 7.025
    # shares = 5
    # average = 7.025 / 5 = 1.405
    # rounded to cents with ROUND_HALF_UP = 1.41
    assert h.average_cost() == Decimal('1.41')

def test_average_cost_after_sell():
    h = lots.Holdings()
    h.buy(5, Decimal('2.00'))
    h.buy(5, Decimal('4.00'))
    h.sell(7)
    # sold 5 at 2.00 + 2 at 4.00 = cost 5*2 + 2*4 = 10 + 8 = 18
    # remaining 3 shares at 4.00 = cost 12
    # average cost = 12 / 3 = 4.00
    assert h.average_cost() == Decimal('4.00')

def test_sell_leaves_lots_unchanged_on_error():
    h = lots.Holdings()
    h.buy(5, Decimal('1.00'))
    old_lots = [lot[:] for lot in h.lots]
    with pytest.raises(ValueError):
        h.sell(10)
    assert h.lots == old_lots
    assert h.shares() == 5
