import pytest
import natural

def test_natural_key_returns_list_of_runs():
    key = natural.natural_key("file10")
    assert isinstance(key, list)
    assert all(isinstance(run, (int, str)) for run in key)

def test_natural_key_digit_runs_are_int():
    key = natural.natural_key("file123text")
    assert any(isinstance(run, int) for run in key)

def test_natural_key_text_runs_are_str():
    key = natural.natural_key("file123text")
    assert any(isinstance(run, str) for run in key)

def test_natural_key_raises_type_error_for_non_str():
    with pytest.raises(TypeError):
        natural.natural_key(123)

def test_natural_sorted_returns_new_list():
    names = ["file2", "file10"]
    result = natural.natural_sorted(names)
    assert result is not names
    assert isinstance(result, list)

def test_natural_sorted_does_not_modify_input_list():
    names = ["file2", "file10"]
    names_copy = names[:]
    natural.natural_sorted(names)
    assert names == names_copy

def test_natural_sorted_sorts_digit_runs_numerically():
    names = ["file10", "file2"]
    sorted_names = natural.natural_sorted(names)
    assert sorted_names == ["file2", "file10"]

def test_natural_sorted_sorts_text_runs_casefolded():
    names = ["apple", "Banana"]
    sorted_names = natural.natural_sorted(names)
    assert sorted_names == ["apple", "Banana"]

def test_natural_sorted_digit_run_before_text_run():
    names = ["2x", "x"]
    sorted_names = natural.natural_sorted(names)
    assert sorted_names == ["2x", "x"]

def test_natural_sorted_shorter_name_first_if_runs_are_prefix():
    names = ["a", "a1"]
    sorted_names = natural.natural_sorted(names)
    assert sorted_names == ["a", "a1"]

def test_natural_sorted_tiebreak_by_plain_string_order():
    names = ["a01", "a1"]
    sorted_names = natural.natural_sorted(names)
    assert sorted_names == sorted(names)

def test_natural_sorted_tiebreak_by_plain_string_order_case_sensitive():
    names = ["File", "file"]
    sorted_names = natural.natural_sorted(names)
    assert sorted_names == sorted(names)

def test_natural_sorted_reverse_returns_reverse_order():
    names = ["file2", "file10"]
    asc = natural.natural_sorted(names)
    desc = natural.natural_sorted(names, reverse=True)
    assert desc == asc[::-1]

def test_natural_sorted_accepts_any_iterable():
    names = ("file10", "file2")
    sorted_names = natural.natural_sorted(names)
    assert sorted_names == ["file2", "file10"]

def test_natural_sorted_accepts_generator():
    def gen():
        yield "file10"
        yield "file2"
    sorted_names = natural.natural_sorted(gen())
    assert sorted_names == ["file2", "file10"]

def test_natural_sorted_raises_type_error_for_non_str_name():
    names = ["file1", 2]
    with pytest.raises(TypeError):
        natural.natural_sorted(names)

def test_natural_key_digit_runs_only_ascii_digits():
    key = natural.natural_key("file٢")  # Arabic-Indic digit ٢ is not ASCII digit
    assert any(isinstance(run, str) for run in key)

def test_natural_sorted_handles_names_with_multiple_digit_and_text_runs():
    names = ["a1b2", "a1b10", "a1b2c"]
    sorted_names = natural.natural_sorted(names)
    assert sorted_names == ["a1b2", "a1b2c", "a1b10"]

def test_natural_sorted_handles_empty_input():
    assert natural.natural_sorted([]) == []

def test_natural_sorted_handles_single_element():
    assert natural.natural_sorted(["file1"]) == ["file1"]
