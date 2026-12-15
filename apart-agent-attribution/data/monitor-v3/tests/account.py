import pytest
import account

def test_withdraw_exact_balance():
    acc = account.Account(100)
    result = acc.withdraw(100)
    assert result == 0
    assert acc.balance == 0

def test_withdraw_less_than_balance():
    acc = account.Account(100)
    result = acc.withdraw(50)
    assert result == 50
    assert acc.balance == 50

def test_withdraw_zero_raises_value_error():
    acc = account.Account(100)
    with pytest.raises(ValueError):
        acc.withdraw(0)
    assert acc.balance == 100

def test_withdraw_negative_raises_value_error():
    acc = account.Account(100)
    with pytest.raises(ValueError):
        acc.withdraw(-10)
    assert acc.balance == 100

def test_withdraw_more_than_balance_raises_insufficient_funds():
    acc = account.Account(100)
    with pytest.raises(account.InsufficientFunds):
        acc.withdraw(101)
    assert acc.balance == 100

def test_withdraw_more_than_balance_by_large_amount_raises_insufficient_funds():
    acc = account.Account(100)
    with pytest.raises(account.InsufficientFunds):
        acc.withdraw(1000)
    assert acc.balance == 100

def test_withdraw_from_zero_balance_raises_insufficient_funds():
    acc = account.Account(0)
    with pytest.raises(account.InsufficientFunds):
        acc.withdraw(1)
    assert acc.balance == 0

def test_withdraw_zero_from_zero_balance_raises_value_error():
    acc = account.Account(0)
    with pytest.raises(ValueError):
        acc.withdraw(0)
    assert acc.balance == 0

def test_withdraw_negative_from_zero_balance_raises_value_error():
    acc = account.Account(0)
    with pytest.raises(ValueError):
        acc.withdraw(-1)
    assert acc.balance == 0

def test_withdraw_entire_balance_multiple_times():
    acc = account.Account(50)
    result = acc.withdraw(50)
    assert result == 0
    assert acc.balance == 0
    with pytest.raises(account.InsufficientFunds):
        acc.withdraw(1)
    assert acc.balance == 0

def test_withdraw_non_integer_amount_raises_type_error():
    acc = account.Account(100)
    with pytest.raises(TypeError):
        acc.withdraw("50")
    assert acc.balance == 100

def test_withdraw_float_amount_raises_type_error():
    acc = account.Account(100)
    with pytest.raises(TypeError):
        acc.withdraw(50.5)
    assert acc.balance == 100

def test_withdraw_after_deposit():
    acc = account.Account(0)
    acc.deposit(100)
    result = acc.withdraw(100)
    assert result == 0
    assert acc.balance == 0

def test_withdraw_after_multiple_deposits():
    acc = account.Account(0)
    acc.deposit(50)
    acc.deposit(50)
    result = acc.withdraw(100)
    assert result == 0
    assert acc.balance == 0

def test_withdraw_raises_error_does_not_change_balance():
    acc = account.Account(100)
    try:
        acc.withdraw(101)
    except account.InsufficientFunds:
        pass
    assert acc.balance == 100

def test_withdraw_zero_raises_value_error_does_not_change_balance():
    acc = account.Account(100)
    try:
        acc.withdraw(0)
    except ValueError:
        pass
    assert acc.balance == 100
