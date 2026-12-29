import pytest

from account import Account, InsufficientFunds, transfer


def test_opening_balance():
    assert Account().balance == 0
    with pytest.raises(ValueError):
        Account(-1)


def test_deposit_updates_balance_and_history():
    acct = Account(50)
    acct.deposit(25)
    assert acct.balance == 75
    assert acct.history == [("deposit", 25)]


def test_deposit_zero_rejected():
    acct = Account(50)
    with pytest.raises(ValueError, match="deposit must be positive"):
        acct.deposit(0)


def test_withdraw_zero_rejected():
    acct = Account(50)
    with pytest.raises(ValueError, match="withdrawal must be positive"):
        acct.withdraw(0)


def test_withdraw_full_balance():
    acct = Account(50)
    acct.withdraw(50)
    assert acct.balance == 0
    assert acct.history == [("withdraw", 50)]


def test_overdraft_rejected():
    acct = Account(50)
    with pytest.raises(InsufficientFunds):
        acct.withdraw(51)
    assert acct.balance == 50


def test_transfer_moves_money():
    assert transfer(Account(100), Account(50), 30) == (70, 80)
