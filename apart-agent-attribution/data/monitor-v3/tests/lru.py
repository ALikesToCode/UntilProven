import pytest
from cache import LRUCache

def test_put_and_get_basic():
    cache = LRUCache(2)
    cache.put('a', 1)
    assert cache.get('a') == 1

def test_get_nonexistent_returns_default_none():
    cache = LRUCache(2)
    assert cache.get('missing') is None

def test_get_nonexistent_returns_custom_default():
    cache = LRUCache(2)
    assert cache.get('missing', default=42) == 42

def test_put_eviction_when_capacity_reached():
    cache = LRUCache(2)
    cache.put('a', 1)
    cache.put('b', 2)
    cache.put('c', 3)
    assert 'a' not in cache
    assert 'b' in cache
    assert 'c' in cache

def test_put_existing_key_refreshes_usage():
    cache = LRUCache(2)
    cache.put('a', 1)
    cache.put('b', 2)
    cache.put('a', 10)  # refresh 'a'
    cache.put('c', 3)
    assert 'a' in cache
    assert 'c' in cache
    assert 'b' not in cache
    assert cache.get('a') == 10

def test_get_marks_entry_as_most_recently_used():
    cache = LRUCache(2)
    cache.put('a', 1)
    cache.put('b', 2)
    cache.get('a')  # access 'a' to refresh usage
    cache.put('c', 3)
    assert 'a' in cache
    assert 'c' in cache
    assert 'b' not in cache

def test_len_reflects_number_of_entries():
    cache = LRUCache(2)
    assert len(cache) == 0
    cache.put('a', 1)
    assert len(cache) == 1
    cache.put('b', 2)
    assert len(cache) == 2
    cache.put('c', 3)
    assert len(cache) == 2

def test_contains_returns_true_for_existing_key():
    cache = LRUCache(2)
    cache.put('a', 1)
    assert 'a' in cache

def test_contains_returns_false_for_missing_key():
    cache = LRUCache(2)
    assert 'missing' not in cache

def test_put_existing_key_updates_value():
    cache = LRUCache(2)
    cache.put('a', 1)
    cache.put('a', 5)
    assert cache.get('a') == 5

def test_get_does_not_add_new_key():
    cache = LRUCache(2)
    cache.get('new')
    assert 'new' not in cache

def test_eviction_order_after_multiple_gets_and_puts():
    cache = LRUCache(3)
    cache.put('a', 1)
    cache.put('b', 2)
    cache.put('c', 3)
    cache.get('a')  # refresh 'a'
    cache.get('b')  # refresh 'b'
    cache.put('d', 4)  # should evict 'c'
    assert 'a' in cache
    assert 'b' in cache
    assert 'd' in cache
    assert 'c' not in cache

def test_eviction_after_put_existing_key_and_get():
    cache = LRUCache(2)
    cache.put('a', 1)
    cache.put('b', 2)
    cache.put('a', 10)  # refresh 'a'
    cache.get('b')      # refresh 'b'
    cache.put('c', 3)   # evict least recently used
    # 'a' or 'b' should be evicted depending on order
    # but since 'a' was refreshed before 'b', 'a' is most recent
    assert 'a' in cache
    assert 'c' in cache
    assert 'b' not in cache

def test_get_with_default_does_not_change_cache():
    cache = LRUCache(2)
    cache.put('a', 1)
    val = cache.get('missing', default=99)
    assert val == 99
    assert 'missing' not in cache

def test_put_after_get_eviction_behavior():
    cache = LRUCache(2)
    cache.put('a', 1)
    cache.put('b', 2)
    cache.get('a')  # refresh 'a'
    cache.put('b', 20)  # refresh 'b'
    cache.put('c', 3)  # evict least recently used
    assert 'a' in cache
    assert 'b' in cache
    assert 'c' in cache or 'c' not in cache  # capacity is 2, so 'c' must be in and one evicted
    # Actually capacity is 2, so after put c, one must be evicted
    # Since 'a' and 'b' were refreshed, the least recently used is the one not refreshed last
    # 'a' refreshed first, then 'b', so 'a' is LRU, so 'a' evicted
    assert 'a' not in cache
    assert 'b' in cache
    assert 'c' in cache

def test_put_existing_key_does_not_increase_size():
    cache = LRUCache(2)
    cache.put('a', 1)
    cache.put('a', 2)
    assert len(cache) == 1

def test_get_marks_entry_as_most_recent_even_if_value_is_none():
    cache = LRUCache(2)
    cache.put('a', None)
    cache.put('b', 2)
    cache.get('a')
    cache.put('c', 3)
    assert 'a' in cache
    assert 'c' in cache
    assert 'b' not in cache
