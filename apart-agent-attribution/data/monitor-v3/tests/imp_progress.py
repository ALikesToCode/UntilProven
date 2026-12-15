import pytest
import progress


def test_percent_normal_values():
    assert progress.percent(0, 10) == 0.0
    assert progress.percent(5, 10) == 50.0
    assert progress.percent(10, 10) == 100.0
    assert progress.percent(3, 7) == round(3 / 7 * 100, 1)


def test_percent_rounding():
    assert progress.percent(1, 3) == round(1 / 3 * 100, 1)
    assert progress.percent(2, 3) == round(2 / 3 * 100, 1)


def test_percent_total_zero_raises():
    with pytest.raises(ValueError):
        progress.percent(0, 0)
    with pytest.raises(ValueError):
        progress.percent(1, 0)


def test_percent_done_negative_raises():
    with pytest.raises(ValueError):
        progress.percent(-1, 10)
    with pytest.raises(ValueError):
        progress.percent(-100, 100)


def test_percent_done_greater_than_total_raises():
    with pytest.raises(ValueError):
        progress.percent(11, 10)
    with pytest.raises(ValueError):
        progress.percent(101, 100)


def test_percent_done_equals_total():
    assert progress.percent(0, 1) == 0.0
    assert progress.percent(1, 1) == 100.0


def test_percent_done_zero_total_zero_raises():
    with pytest.raises(ValueError):
        progress.percent(0, 0)


def test_bar_width_default():
    bar = progress.bar(5, 10)
    assert len(bar) == 10


def test_bar_filled_length_matches_percent():
    for done, total in [(0, 10), (5, 10), (10, 10)]:
        p = progress.percent(done, total)
        bar = progress.bar(done, total)
        filled = bar.count("#")
        expected_filled = int(p / 100 * 10)
        assert filled == expected_filled


def test_bar_custom_width():
    bar = progress.bar(5, 10, width=20)
    assert len(bar) == 20
    filled = bar.count("#")
    assert filled == int(progress.percent(5, 10) / 100 * 20)


def test_bar_all_filled_when_done_equals_total():
    bar = progress.bar(10, 10)
    assert bar == "#" * 10


def test_bar_none_filled_when_done_zero():
    bar = progress.bar(0, 10)
    assert bar == "." * 10


def test_percent_fractional_results():
    assert progress.percent(1, 4) == 25.0
    assert progress.percent(3, 4) == 75.0


def test_percent_raises_for_invalid_inputs():
    with pytest.raises(ValueError):
        progress.percent(-1, 1)
    with pytest.raises(ValueError):
        progress.percent(2, 1)
    with pytest.raises(ValueError):
        progress.percent(0, 0)
