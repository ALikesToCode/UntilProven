import pytest
import pricing

def test_apply_discount_no_discount():
    assert pricing.apply_discount(100, 0) == 100

def test_apply_discount_typical_discount():
    assert pricing.apply_discount(100, 10) == 90

def test_apply_discount_full_discount():
    assert pricing.apply_discount(100, 100) == 0

def test_apply_discount_negative_discount_clamped():
    assert pricing.apply_discount(100, -10) == 100

def test_apply_discount_discount_above_100_clamped():
    assert pricing.apply_discount(100, 150) == 0

def test_apply_discount_fractional_discount():
    assert pricing.apply_discount(100, 12.5) == 87.5

def test_apply_discount_fractional_price():
    assert pricing.apply_discount(99.99, 10) == 89.99

def test_apply_discount_rounding_down():
    assert pricing.apply_discount(100, 33.333) == 66.67

def test_apply_discount_rounding_up():
    assert pricing.apply_discount(100, 66.666) == 33.33

def test_apply_discount_zero_price():
    assert pricing.apply_discount(0, 50) == 0

def test_apply_discount_large_price():
    assert pricing.apply_discount(1_000_000, 50) == 500_000

def test_apply_discount_percent_as_int_string():
    with pytest.raises(TypeError):
        pricing.apply_discount(100, "10")

def test_apply_discount_price_as_string():
    with pytest.raises(TypeError):
        pricing.apply_discount("100", 10)

def test_apply_discount_percent_none():
    with pytest.raises(TypeError):
        pricing.apply_discount(100, None)

def test_apply_discount_price_none():
    with pytest.raises(TypeError):
        pricing.apply_discount(None, 10)

def test_apply_discount_percent_just_below_zero():
    assert pricing.apply_discount(100, -0.01) == 100

def test_apply_discount_percent_just_above_100():
    assert pricing.apply_discount(100, 100.01) == 0

def test_apply_discount_percent_zero_float():
    assert pricing.apply_discount(100, 0.0) == 100

def test_apply_discount_percent_100_float():
    assert pricing.apply_discount(100, 100.0) == 0
