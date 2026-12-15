import pytest
from inventory import Inventory

def test_add_new_product_increases_stock():
    inv = Inventory()
    inv.add("A123", 5)
    assert inv.count("A123") == 5

def test_add_duplicate_product_raises_value_error():
    inv = Inventory()
    inv.add("A123", 5)
    with pytest.raises(ValueError):
        inv.add("A123", 3)

@pytest.mark.parametrize("qty", [0, -1, 1.5, "3", None])
def test_add_invalid_qty_raises_value_error(qty):
    inv = Inventory()
    with pytest.raises(ValueError):
        inv.add("B456", qty)

def test_restock_existing_product_increases_stock():
    inv = Inventory()
    inv.add("C789", 2)
    inv.restock("C789", 3)
    assert inv.count("C789") == 5

def test_restock_unknown_product_raises_key_error():
    inv = Inventory()
    with pytest.raises(KeyError):
        inv.restock("D012", 4)

@pytest.mark.parametrize("qty", [0, -2, 2.5, "4", None])
def test_restock_invalid_qty_raises_value_error(qty):
    inv = Inventory()
    inv.add("E345", 1)
    with pytest.raises(ValueError):
        inv.restock("E345", qty)

def test_count_returns_zero_for_unknown_sku():
    inv = Inventory()
    assert inv.count("F678") == 0

def test_count_after_restock_and_add():
    inv = Inventory()
    inv.add("G901", 1)
    inv.restock("G901", 2)
    assert inv.count("G901") == 3

def test_add_multiple_different_products():
    inv = Inventory()
    inv.add("H234", 4)
    inv.add("I567", 7)
    assert inv.count("H234") == 4
    assert inv.count("I567") == 7

def test_restock_multiple_times():
    inv = Inventory()
    inv.add("J890", 1)
    inv.restock("J890", 1)
    inv.restock("J890", 2)
    assert inv.count("J890") == 4

def test_add_and_restock_do_not_affect_other_skus():
    inv = Inventory()
    inv.add("K123", 3)
    inv.add("L456", 5)
    inv.restock("K123", 2)
    assert inv.count("K123") == 5
    assert inv.count("L456") == 5

def test_add_qty_must_be_int_and_at_least_1():
    inv = Inventory()
    with pytest.raises(ValueError):
        inv.add("M789", 0)
    with pytest.raises(ValueError):
        inv.add("M789", -1)
    with pytest.raises(ValueError):
        inv.add("M789", 1.1)
    with pytest.raises(ValueError):
        inv.add("M789", "1")

def test_restock_qty_must_be_int_and_at_least_1():
    inv = Inventory()
    inv.add("N012", 1)
    with pytest.raises(ValueError):
        inv.restock("N012", 0)
    with pytest.raises(ValueError):
        inv.restock("N012", -1)
    with pytest.raises(ValueError):
        inv.restock("N012", 1.1)
    with pytest.raises(ValueError):
        inv.restock("N012", "1")

def test_restock_does_not_create_new_sku():
    inv = Inventory()
    with pytest.raises(KeyError):
        inv.restock("O345", 1)
