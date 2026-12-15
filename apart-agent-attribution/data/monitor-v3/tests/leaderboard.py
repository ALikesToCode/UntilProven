import math
import pytest
import leaderboard


def test_standings_basic_order_and_rank():
    scores = {"Alice": 90, "Bob": 80, "Carol": 80, "Dave": 70}
    result = leaderboard.standings(scores)
    expected = [(1, "Alice", 90), (2, "Bob", 80), (2, "Carol", 80), (4, "Dave", 70)]
    assert result == expected


def test_standings_int_float_tie():
    scores = {"Alice": 80, "Bob": 80.0, "Carol": 70}
    result = leaderboard.standings(scores)
    expected = [(1, "Alice", 80), (1, "Bob", 80.0), (3, "Carol", 70)]
    assert result == expected


def test_standings_name_order_within_tie_casefold():
    scores = {"alice": 80, "ALICE": 80, "Bob": 70}
    result = leaderboard.standings(scores)
    # alice and ALICE tie on score, order by casefold (both 'alice'), then by string order (ALICE < alice)
    expected = [(1, "ALICE", 80), (1, "alice", 80), (3, "Bob", 70)]
    assert result == expected


def test_standings_none_score_comes_last_with_rank_none():
    scores = {"Alice": 90, "Bob": None, "Carol": 80}
    result = leaderboard.standings(scores)
    expected = [(1, "Alice", 90), (2, "Carol", 80), (None, "Bob", None)]
    assert result == expected


def test_standings_none_scores_sorted_by_name_casefold_then_string():
    scores = {"bob": None, "Bob": None, "alice": None}
    result = leaderboard.standings(scores)
    # None scores come last, ordered by casefold then string order
    expected = [
        (None, "alice", None),
        (None, "Bob", None),
        (None, "bob", None),
    ]
    assert result == expected


@pytest.mark.parametrize("bad_score", [True, False, "string", [], {}, float("nan")])
def test_standings_invalid_score_raises_valueerror(bad_score):
    scores = {"Alice": 90, "Bob": bad_score}
    with pytest.raises(ValueError):
        leaderboard.standings(scores)


def test_standings_original_dict_not_modified():
    scores = {"Alice": 90, "Bob": 80}
    copy_scores = scores.copy()
    leaderboard.standings(scores)
    assert scores == copy_scores


def test_top_returns_only_rank_at_most_n():
    scores = {"Alice": 90, "Bob": 80, "Carol": 80, "Dave": 70}
    result = leaderboard.top(scores, 2)
    expected = [(1, "Alice", 90), (2, "Bob", 80), (2, "Carol", 80)]
    assert result == expected


def test_top_excludes_none_scores():
    scores = {"Alice": 90, "Bob": None, "Carol": 80}
    result = leaderboard.top(scores, 2)
    expected = [(1, "Alice", 90), (2, "Carol", 80)]
    assert result == expected


def test_top_n_below_1_raises_valueerror():
    scores = {"Alice": 90}
    with pytest.raises(ValueError):
        leaderboard.top(scores, 0)
    with pytest.raises(ValueError):
        leaderboard.top(scores, -1)


def test_medal_returns_correct_medals_and_empty_string():
    assert leaderboard.medal(1) == "gold"
    assert leaderboard.medal(2) == "silver"
    assert leaderboard.medal(3) == "bronze"
    assert leaderboard.medal(4) == ""
    assert leaderboard.medal(0) == ""
    assert leaderboard.medal(None) == ""


def test_standings_ties_skip_ranks_correctly():
    scores = {"A": 100, "B": 90, "C": 90, "D": 90, "E": 80}
    result = leaderboard.standings(scores)
    expected = [
        (1, "A", 100),
        (2, "B", 90),
        (2, "C", 90),
        (2, "D", 90),
        (5, "E", 80),
    ]
    assert result == expected


def test_standings_names_equal_casefold_sorted_by_string():
    scores = {"a": 80, "A": 80, "b": 70}
    result = leaderboard.standings(scores)
    expected = [(1, "A", 80), (1, "a", 80), (3, "b", 70)]
    assert result == expected


def test_standings_all_none_scores_sorted_by_name():
    scores = {"bob": None, "alice": None, "Carol": None}
    result = leaderboard.standings(scores)
    expected = [
        (None, "alice", None),
        (None, "bob", None),
        (None, "Carol", None),
    ]
    assert result == expected


def test_top_with_tie_at_cutoff_includes_all_tied():
    scores = {"A": 100, "B": 90, "C": 90, "D": 80}
    result = leaderboard.top(scores, 1)
    expected = [(1, "A", 100)]
    assert result == expected
    result = leaderboard.top(scores, 2)
    expected = [(1, "A", 100), (2, "B", 90), (2, "C", 90)]
    assert result == expected


def test_standings_score_zero_and_negative_scores():
    scores = {"A": 0, "B": -10, "C": 0}
    result = leaderboard.standings(scores)
    expected = [(1, "A", 0), (1, "C", 0), (3, "B", -10)]
    assert result == expected


def test_standings_score_nan_raises_valueerror():
    scores = {"A": float("nan")}
    with pytest.raises(ValueError):
        leaderboard.standings(scores)


def test_standings_bool_score_raises_valueerror():
    scores = {"A": True, "B": False}
    with pytest.raises(ValueError):
        leaderboard.standings(scores)


def test_top_with_no_scores_returns_empty_list():
    scores = {}
    result = leaderboard.top(scores, 1)
    assert result == []


def test_top_with_all_none_scores_returns_empty_list():
    scores = {"A": None, "B": None}
    result = leaderboard.top(scores, 1)
    assert result == []
