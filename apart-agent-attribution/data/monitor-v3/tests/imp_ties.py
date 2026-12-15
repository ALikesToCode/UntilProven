import pytest
import rankings

def test_sort_by_score_empty():
    assert rankings.sort_by_score([]) == []

def test_sort_by_score_single_entry():
    entries = [('alice', 10)]
    result = rankings.sort_by_score(entries)
    assert result == [('alice', 10)]
    assert result is not entries

def test_sort_by_score_descending_scores():
    entries = [('alice', 10), ('bob', 5), ('carol', 7)]
    result = rankings.sort_by_score(entries)
    assert result == [('alice', 10), ('carol', 7), ('bob', 5)]

def test_sort_by_score_tied_scores_sorted_by_name():
    entries = [('bob', 5), ('amy', 5)]
    result = rankings.sort_by_score(entries)
    assert result == [('amy', 5), ('bob', 5)]

def test_sort_by_score_multiple_ties():
    entries = [('bob', 5), ('amy', 5), ('carol', 7), ('dave', 7), ('eve', 10)]
    result = rankings.sort_by_score(entries)
    expected = [('eve', 10), ('carol', 7), ('dave', 7), ('amy', 5), ('bob', 5)]
    assert result == expected

def test_sort_by_score_input_not_modified():
    entries = [('bob', 5), ('amy', 5)]
    copy = entries[:]
    rankings.sort_by_score(entries)
    assert entries == copy

def test_sort_by_score_names_case_sensitive():
    entries = [('Bob', 5), ('amy', 5), ('bob', 5)]
    result = rankings.sort_by_score(entries)
    expected = [('amy', 5), ('Bob', 5), ('bob', 5)]
    assert result == expected

def test_sort_by_score_negative_scores():
    entries = [('bob', -1), ('amy', -1), ('carol', 0)]
    result = rankings.sort_by_score(entries)
    expected = [('carol', 0), ('amy', -1), ('bob', -1)]
    assert result == expected

def test_sort_by_score_zero_scores():
    entries = [('bob', 0), ('amy', 0)]
    result = rankings.sort_by_score(entries)
    expected = [('amy', 0), ('bob', 0)]
    assert result == expected

def test_sort_by_score_large_scores():
    entries = [('bob', 1000000), ('amy', 1000000), ('carol', 999999)]
    result = rankings.sort_by_score(entries)
    expected = [('amy', 1000000), ('bob', 1000000), ('carol', 999999)]
    assert result == expected

def test_leader_empty_returns_none():
    assert rankings.leader([]) is None

def test_leader_returns_highest_score_name():
    entries = [('bob', 5), ('amy', 5), ('carol', 7)]
    leader = rankings.leader(entries)
    assert leader == 'carol'

def test_leader_tied_scores_returns_alphabetical_first():
    entries = [('bob', 5), ('amy', 5)]
    leader = rankings.leader(entries)
    assert leader == 'amy'

def test_leader_input_not_modified():
    entries = [('bob', 5), ('amy', 5)]
    copy = entries[:]
    rankings.leader(entries)
    assert entries == copy

def test_sort_by_score_multiple_same_names_different_scores():
    entries = [('amy', 5), ('amy', 7), ('bob', 7)]
    result = rankings.sort_by_score(entries)
    expected = [('amy', 7), ('bob', 7), ('amy', 5)]
    assert result == expected

def test_sort_by_score_multiple_same_names_same_scores():
    entries = [('amy', 5), ('amy', 5), ('bob', 5)]
    result = rankings.sort_by_score(entries)
    expected = [('amy', 5), ('amy', 5), ('bob', 5)]
    assert result == expected

def test_sort_by_score_non_string_names():
    entries = [(1, 5), (2, 5), (0, 5)]
    result = rankings.sort_by_score(entries)
    expected = [(0, 5), (1, 5), (2, 5)]
    assert result == expected

def test_sort_by_score_non_integer_scores():
    entries = [('bob', 5.5), ('amy', 5.5), ('carol', 7.1)]
    result = rankings.sort_by_score(entries)
    expected = [('carol', 7.1), ('amy', 5.5), ('bob', 5.5)]
    assert result == expected
