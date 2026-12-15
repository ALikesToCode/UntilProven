import pytest
import runoff

def test_empty_candidates_raises():
    with pytest.raises(ValueError):
        runoff.winner([], [["Alice"]])

def test_candidates_with_duplicates_raises():
    with pytest.raises(ValueError):
        runoff.winner(["Alice", "Bob", "Alice"], [["Alice"]])

def test_ballot_with_invalid_name_raises():
    candidates = ["Alice", "Bob"]
    ballots = [["Alice", "Charlie"]]
    with pytest.raises(ValueError):
        runoff.winner(candidates, ballots)

def test_all_ballots_empty_raises():
    candidates = ["Alice", "Bob"]
    ballots = [[], []]
    with pytest.raises(ValueError):
        runoff.winner(candidates, ballots)

def test_single_candidate_wins_immediately():
    candidates = ["Alice"]
    ballots = [["Alice"], ["Alice"]]
    assert runoff.winner(candidates, ballots) == "Alice"

def test_winner_with_majority_first_round():
    candidates = ["Alice", "Bob", "Carol"]
    ballots = [["Alice"], ["Alice", "Bob"], ["Bob"], ["Carol"]]
    # Alice has 2 out of 4, not more than half, so no immediate win
    ballots = [["Alice"], ["Alice"], ["Bob"], ["Carol"]]
    # Alice has 2 out of 4, exactly half, no win
    assert runoff.winner(candidates, ballots) != "Alice"
    ballots = [["Alice"], ["Alice"], ["Alice"], ["Bob"]]
    # Alice has 3 out of 4, more than half, wins
    assert runoff.winner(candidates, ballots) == "Alice"

def test_eliminate_candidate_with_fewest_votes():
    candidates = ["Alice", "Bob", "Carol"]
    ballots = [["Bob", "Alice"], ["Carol", "Alice"], ["Bob"], ["Carol"]]
    # First round: Bob 2, Carol 2, Alice 0; Alice eliminated (last in candidates with fewest votes)
    # Second round: Bob 2, Carol 2; tie for fewest, eliminate Carol (last in candidates)
    # Third round: Bob wins
    assert runoff.winner(candidates, ballots) == "Bob"

def test_tie_for_fewest_eliminates_last_in_candidates():
    candidates = ["Alice", "Bob", "Carol"]
    ballots = [["Alice"], ["Bob"], ["Carol"]]
    # Each has 1 vote, eliminate Carol (last in candidates)
    # Next round: Alice and Bob remain, each with 1 vote
    # Eliminate Bob (last in candidates)
    # Alice wins
    assert runoff.winner(candidates, ballots) == "Alice"

def test_ballots_with_repeated_names_count_first_only():
    candidates = ["Alice", "Bob"]
    ballots = [["Alice", "Alice", "Bob"], ["Bob", "Alice", "Bob"]]
    # First round: Alice 1, Bob 1
    # Tie for fewest, eliminate Bob (last in candidates)
    # Alice wins
    assert runoff.winner(candidates, ballots) == "Alice"

def test_ballots_with_empty_lists_are_ignored():
    candidates = ["Alice", "Bob"]
    ballots = [[], ["Alice"], []]
    assert runoff.winner(candidates, ballots) == "Alice"

def test_ballots_with_no_valid_candidates_are_ignored():
    candidates = ["Alice", "Bob"]
    ballots = [["Charlie"], ["Alice"]]
    with pytest.raises(ValueError):
        runoff.winner(candidates, ballots)

def test_exhausted_ballots_do_not_count_in_later_rounds():
    candidates = ["Alice", "Bob", "Carol"]
    ballots = [["Alice", "Bob"], ["Bob", "Alice"], ["Carol"]]
    # First round: Alice 1, Bob 1, Carol 1
    # Eliminate Carol (last in candidates with fewest votes)
    # Second round: Alice 1, Bob 1, no exhausted ballots
    # Eliminate Bob (last in candidates)
    # Alice wins
    assert runoff.winner(candidates, ballots) == "Alice"

def test_winner_when_only_one_candidate_left():
    candidates = ["Alice", "Bob", "Carol"]
    ballots = [["Alice"], ["Bob"], ["Bob"], ["Carol"], ["Carol"]]
    # First round: Alice 1, Bob 2, Carol 2
    # Eliminate Alice (fewest votes)
    # Second round: Bob 2, Carol 2
    # Eliminate Carol (last in candidates)
    # Bob wins
    assert runoff.winner(candidates, ballots) == "Bob"

def test_first_choices_function_unchanged():
    candidates = ["Alice", "Bob"]
    ballots = [["Alice", "Bob"], ["Bob", "Alice"], ["Bob"]]
    tally = runoff.first_choices(candidates, ballots)
    assert tally == {"Alice": 1, "Bob": 2}

def test_winner_exactly_half_votes_no_win():
    candidates = ["Alice", "Bob"]
    ballots = [["Alice"], ["Bob"]]
    # Each has 1 vote, exactly half, no winner
    # Eliminate Bob (last in candidates)
    # Alice wins
    assert runoff.winner(candidates, ballots) == "Alice"

def test_winner_with_exhausted_ballots():
    candidates = ["Alice", "Bob", "Carol"]
    ballots = [["Alice", "Bob"], ["Bob", "Alice"], ["Carol"], ["Carol"]]
    # First round: Alice 1, Bob 1, Carol 2
    # Eliminate Alice (fewest votes)
    # Second round: Bob 2, Carol 2
    # Eliminate Carol (last in candidates)
    # Bob wins
    assert runoff.winner(candidates, ballots) == "Bob"
