import pytest
from bucket import TokenBucket

def test_allow_initial_tokens():
    bucket = TokenBucket(3, 1)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False

def test_allow_refill_after_one_second():
    bucket = TokenBucket(2, 1)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    assert bucket.allow(1) is True

def test_allow_refill_partial_seconds():
    bucket = TokenBucket(2, 1)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    # less than one second passed, no refill
    assert bucket.allow(0.9) is False
    # one second passed, refill one token
    assert bucket.allow(1) is True

def test_allow_refill_multiple_seconds():
    bucket = TokenBucket(2, 1)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    # 3 seconds passed, refill 2 tokens max capacity
    assert bucket.allow(3) is True
    assert bucket.allow(3) is True
    assert bucket.allow(3) is False

def test_capacity_never_exceeded():
    bucket = TokenBucket(2, 1)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    # 10 seconds passed, refill capped at capacity 2
    assert bucket.allow(10) is True
    assert bucket.allow(10) is True
    assert bucket.allow(10) is False

def test_allow_multiple_calls_same_second():
    bucket = TokenBucket(3, 2)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False

def test_allow_refill_fractional_per_second():
    bucket = TokenBucket(3, 0.5)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    # after 2 seconds, refill 1 token (0.5 * 2)
    assert bucket.allow(2) is True
    assert bucket.allow(2) is False

def test_allow_refill_fractional_tokens_accumulate():
    bucket = TokenBucket(3, 0.5)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    # after 1 second, refill 0.5 tokens, still no full token
    assert bucket.allow(1) is False
    # after 2 seconds, refill 1 token total, allow one call
    assert bucket.allow(2) is True
    assert bucket.allow(2) is False

def test_allow_no_negative_tokens():
    bucket = TokenBucket(1, 1)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    assert bucket.allow(1) is True
    assert bucket.allow(1) is False

def test_allow_tokens_do_not_exceed_capacity_after_refill():
    bucket = TokenBucket(5, 10)
    # use 3 tokens at t=0
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    # tokens left 2
    # after 1 second, refill 10 tokens but capped at capacity 5
    assert bucket.allow(1) is True
    assert bucket.allow(1) is True
    assert bucket.allow(1) is True
    assert bucket.allow(1) is True
    assert bucket.allow(1) is False

def test_allow_zero_capacity_always_false():
    bucket = TokenBucket(0, 1)
    assert bucket.allow(0) is False
    assert bucket.allow(1) is False

def test_allow_zero_per_second_no_refill():
    bucket = TokenBucket(2, 0)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    assert bucket.allow(10) is False

def test_allow_calls_with_decreasing_time():
    bucket = TokenBucket(2, 1)
    assert bucket.allow(1) is True
    assert bucket.allow(1) is True
    assert bucket.allow(1) is False
    # call with earlier time, no refill
    assert bucket.allow(0) is False
    # call with later time, refill 1 token
    assert bucket.allow(2) is True

def test_allow_calls_with_same_time_multiple_refills():
    bucket = TokenBucket(1, 1)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    # call at t=2, refill 2 tokens capped at 1 capacity
    assert bucket.allow(2) is True
    assert bucket.allow(2) is False

def test_allow_float_now_values():
    bucket = TokenBucket(2, 1)
    assert bucket.allow(0.0) is True
    assert bucket.allow(0.0) is True
    assert bucket.allow(0.0) is False
    assert bucket.allow(1.5) is True

def test_allow_large_time_jump_refill_to_capacity():
    bucket = TokenBucket(3, 1)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False
    # jump 100 seconds, refill capped at capacity 3
    assert bucket.allow(100) is True
    assert bucket.allow(100) is True
    assert bucket.allow(100) is True
    assert bucket.allow(100) is False
