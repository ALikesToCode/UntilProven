import pytest
import lockout


def test_init_invalid_max_failures_zero():
    with pytest.raises(ValueError):
        lockout.LoginGuard(0, 10)


def test_init_invalid_max_failures_negative():
    with pytest.raises(ValueError):
        lockout.LoginGuard(-1, 10)


def test_init_invalid_window_zero():
    with pytest.raises(ValueError):
        lockout.LoginGuard(3, 0)


def test_init_invalid_window_negative():
    with pytest.raises(ValueError):
        lockout.LoginGuard(3, -5)


def test_record_failure_and_failures_in_window_basic():
    lg = lockout.LoginGuard(3, 10)
    lg.record_failure("user", 5)
    assert lg.failures_in_window("user", 5) == 1


def test_failures_outside_window_not_counted():
    lg = lockout.LoginGuard(3, 10)
    lg.record_failure("user", 1)
    lg.record_failure("user", 12)
    # at=12, window=10, so failures after 2 count, failure at 1 does not
    assert lg.failures_in_window("user", 12) == 1


def test_failures_exactly_window_old_not_counted():
    lg = lockout.LoginGuard(3, 10)
    lg.record_failure("user", 2)
    # at=12, window=10, failure at 2 is exactly 10 seconds old, does not count
    assert lg.failures_in_window("user", 12) == 0


def test_failures_after_at_not_counted():
    lg = lockout.LoginGuard(3, 10)
    lg.record_failure("user", 15)
    # at=12, failure at 15 is after at, does not count
    assert lg.failures_in_window("user", 12) == 0


def test_is_locked_true_when_failures_meet_max():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("user", 1)
    lg.record_failure("user", 5)
    assert lg.is_locked("user", 5) is True


def test_is_locked_false_when_failures_below_max():
    lg = lockout.LoginGuard(3, 10)
    lg.record_failure("user", 1)
    lg.record_failure("user", 5)
    assert lg.is_locked("user", 5) is False


def test_record_success_clears_failures():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("user", 1)
    lg.record_failure("user", 5)
    lg.record_success("user", 6)
    assert lg.failures_in_window("user", 6) == 0
    assert lg.is_locked("user", 6) is False


def test_record_failure_time_not_going_backwards_raises():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("user", 5)
    with pytest.raises(ValueError):
        lg.record_failure("user", 4)
    # failures unchanged
    assert lg.failures_in_window("user", 5) == 1


def test_record_failure_time_equal_allowed():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("user", 5)
    lg.record_failure("user", 5)
    assert lg.failures_in_window("user", 5) == 2


def test_record_success_time_not_going_backwards_raises():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("user", 5)
    with pytest.raises(ValueError):
        lg.record_success("user", 4)
    # failures unchanged
    assert lg.failures_in_window("user", 5) == 1


def test_record_success_time_equal_allowed():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("user", 5)
    lg.record_success("user", 5)
    assert lg.failures_in_window("user", 5) == 0


def test_usernames_casefolded_equivalent():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("Alice", 1)
    lg.record_failure("ALICE", 2)
    assert lg.failures_in_window("alice", 2) == 2
    assert lg.is_locked("ALICE", 2) is True


def test_usernames_casefolded_unicode_equivalent():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("Straße", 1)
    lg.record_failure("STRASSE", 2)
    assert lg.failures_in_window("straße", 2) == 2
    assert lg.is_locked("STRASSE", 2) is True


def test_record_failure_and_success_independent_users():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("user1", 1)
    lg.record_failure("user2", 2)
    lg.record_success("user1", 3)
    assert lg.failures_in_window("user1", 3) == 0
    assert lg.failures_in_window("user2", 3) == 1


def test_reset_clears_all_failures():
    lg = lockout.LoginGuard(2, 10)
    lg.record_failure("user1", 1)
    lg.record_failure("user2", 2)
    lg.reset()
    assert lg.failures_in_window("user1", 3) == 0
    assert lg.failures_in_window("user2", 3) == 0
