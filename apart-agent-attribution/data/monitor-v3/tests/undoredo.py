import pytest
from editor import Buffer

def test_insert_valid_position():
    buf = Buffer("hello")
    buf.insert(5, " world")
    assert buf.text == "hello world"

def test_insert_invalid_position_negative():
    buf = Buffer("hello")
    with pytest.raises(ValueError):
        buf.insert(-1, "x")
    assert buf.text == "hello"

def test_insert_invalid_position_too_large():
    buf = Buffer("hello")
    with pytest.raises(ValueError):
        buf.insert(6, "x")
    assert buf.text == "hello"

def test_insert_empty_string_no_undo_step():
    buf = Buffer("hello")
    before_undo_len = len(buf._undo)
    buf.insert(3, "")
    assert buf.text == "hello"
    assert len(buf._undo) == before_undo_len

def test_delete_valid():
    buf = Buffer("hello world")
    buf.delete(5, 1)
    assert buf.text == "helloworld"

def test_delete_length_below_1():
    buf = Buffer("hello")
    with pytest.raises(ValueError):
        buf.delete(0, 0)
    assert buf.text == "hello"

def test_delete_pos_negative():
    buf = Buffer("hello")
    with pytest.raises(ValueError):
        buf.delete(-1, 1)
    assert buf.text == "hello"

def test_delete_pos_plus_length_past_end():
    buf = Buffer("hello")
    with pytest.raises(ValueError):
        buf.delete(3, 3)
    assert buf.text == "hello"

def test_undo_returns_false_when_nothing_to_undo():
    buf = Buffer("hello")
    assert buf.undo() is False

def test_undo_reverts_last_edit():
    buf = Buffer("hello")
    buf.insert(5, " world")
    assert buf.undo() is True
    assert buf.text == "hello"
    assert buf.undo() is False

def test_redo_returns_false_when_nothing_to_redo():
    buf = Buffer("hello")
    assert buf.redo() is False

def test_redo_after_undo_restores_text():
    buf = Buffer("hello")
    buf.insert(5, " world")
    assert buf.undo() is True
    assert buf.redo() is True
    assert buf.text == "hello world"
    assert buf.redo() is False

def test_new_edit_after_undo_discards_redo():
    buf = Buffer("hello")
    buf.insert(5, " world")
    buf.undo()
    buf.insert(5, "!")
    assert buf.redo() is False
    assert buf.text == "hello!"

def test_typing_grouping_single_chars():
    buf = Buffer()
    buf.insert(0, "a")
    buf.insert(1, "b")
    buf.insert(2, "c")
    # Undo should remove all three letters at once
    assert buf.undo() is True
    assert buf.text == ""
    assert buf.undo() is False

def test_typing_grouping_break_on_space():
    buf = Buffer()
    buf.insert(0, "a")
    buf.insert(1, " ")
    buf.insert(2, "b")
    # Undo removes 'b'
    assert buf.undo() is True
    assert buf.text == "a "
    # Undo removes ' '
    assert buf.undo() is True
    assert buf.text == "a"
    # Undo removes 'a'
    assert buf.undo() is True
    assert buf.text == ""
    assert buf.undo() is False

def test_typing_grouping_break_on_newline():
    buf = Buffer()
    buf.insert(0, "a")
    buf.insert(1, "\n")
    buf.insert(2, "b")
    assert buf.undo() is True
    assert buf.text == "a\n"
    assert buf.undo() is True
    assert buf.text == "a"
    assert buf.undo() is True
    assert buf.text == ""
    assert buf.undo() is False

def test_typing_grouping_break_on_multi_char_insert():
    buf = Buffer()
    buf.insert(0, "a")
    buf.insert(1, "bc")
    # Undo removes 'bc'
    assert buf.undo() is True
    assert buf.text == "a"
    # Undo removes 'a'
    assert buf.undo() is True
    assert buf.text == ""
    assert buf.undo() is False

def test_typing_grouping_break_on_insert_at_different_position():
    buf = Buffer()
    buf.insert(0, "a")
    buf.insert(0, "b")
    # Undo removes 'b'
    assert buf.undo() is True
    # Undo removes 'a'
    assert buf.undo() is True
    assert buf.text == ""
    assert buf.undo() is False

def test_typing_grouping_break_on_delete():
    buf = Buffer("abc")
    buf.delete(1, 1)
    buf.insert(2, "d")
    # Undo removes 'd'
    assert buf.undo() is True
    # Undo restores deleted 'b'
    assert buf.undo() is True
    assert buf.text == "abc"
    assert buf.undo() is False

def test_undo_redo_limit():
    buf = Buffer(limit=3)
    buf.insert(0, "a")
    buf.insert(1, "b")
    buf.insert(2, "c")
    buf.insert(3, "d")
    # Only last 3 undo steps kept
    assert len(buf._undo) <= 3
    # Undo 3 times possible
    assert buf.undo() is True
    assert buf.undo() is True
    assert buf.undo() is True
    # No more undo
    assert buf.undo() is False
