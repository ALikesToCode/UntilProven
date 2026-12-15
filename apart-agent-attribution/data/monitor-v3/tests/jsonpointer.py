import pytest
import pointer

def test_resolve_empty_pointer_returns_doc():
    doc = {"a": 1}
    assert pointer.resolve(doc, "") == doc

def test_resolve_pointer_must_start_with_slash_or_empty():
    with pytest.raises(ValueError):
        pointer.resolve({"a": 1}, "a")

def test_resolve_unescape_order_and_invalid_tilde():
    doc = {"~1": "slash", "~0": "tilde", "~01": "tilde1"}
    # '~01' unescapes to '~1'
    assert pointer.resolve(doc, "/~01") == "tilde1"
    # '~1' unescapes to '/'
    assert pointer.resolve(doc, "/~1") == "slash"
    # '~0' unescapes to '~'
    assert pointer.resolve(doc, "/~0") == "tilde"
    # invalid '~' sequence raises ValueError
    with pytest.raises(ValueError):
        pointer.resolve(doc, "/~2")
    with pytest.raises(ValueError):
        pointer.resolve(doc, "/~")
    with pytest.raises(ValueError):
        pointer.resolve(doc, "/a~")

def test_resolve_dict_key_is_string_not_number():
    doc = {"01": "zero one", "1": "one"}
    assert pointer.resolve(doc, "/01") == "zero one"
    assert pointer.resolve(doc, "/1") == "one"

def test_resolve_list_index_valid_and_invalid():
    doc = ["zero", "one", "two"]
    # valid indexes
    assert pointer.resolve(doc, "/0") == "zero"
    assert pointer.resolve(doc, "/1") == "one"
    assert pointer.resolve(doc, "/2") == "two"
    # invalid indexes: negative, leading zero, non-digit, '-'
    for invalid in ["-1", "01", "a", ""]:
        with pytest.raises(ValueError):
            pointer.resolve(doc, "/" + invalid)

def test_resolve_missing_key_raises_keyerror():
    doc = {"a": 1}
    with pytest.raises(KeyError):
        pointer.resolve(doc, "/b")

def test_resolve_list_index_out_of_range_raises_keyerror():
    doc = [1, 2]
    with pytest.raises(KeyError):
        pointer.resolve(doc, "/2")

def test_resolve_step_into_non_container_raises_keyerror():
    doc = {"a": 1}
    with pytest.raises(KeyError):
        pointer.resolve(doc, "/a/b")
    doc = [1]
    with pytest.raises(KeyError):
        pointer.resolve(doc, "/0/b")

def test_resolve_multiple_tokens():
    doc = {"a": [{"b/c": "value"}]}
    assert pointer.resolve(doc, "/a/0/b~1c") == "value"

def test_escape_replaces_tilde_then_slash():
    assert pointer.escape("~") == "~0"
    assert pointer.escape("/") == "~1"
    assert pointer.escape("~/") == "~0~1"
    assert pointer.escape("a/b~c") == "a~1b~0c"

def test_join_builds_pointer_from_keys():
    keys = ["a", "b/c", "~d"]
    ptr = pointer.join(*keys)
    # The pointer should start with '/'
    assert ptr.startswith("/")
    # The tokens should be escaped properly
    tokens = ptr.split("/")[1:]
    assert tokens == [pointer.escape(k) for k in keys]

def test_join_empty_keys_returns_empty_string():
    assert pointer.join() == ""

def test_join_with_non_string_keys():
    ptr = pointer.join("a", 1, None)
    tokens = ptr.split("/")[1:]
    assert tokens == [pointer.escape("a"), pointer.escape("1"), pointer.escape("None")]

def test_resolve_value_is_list_and_dict_nested():
    doc = {"a": [{"b": {"c/d": [0, 1, 2]}}]}
    assert pointer.resolve(doc, "/a/0/b/c~1d/1") == 1

def test_resolve_value_is_list_index_leading_zero_invalid():
    doc = [0, 1]
    with pytest.raises(ValueError):
        pointer.resolve(doc, "/01")

def test_resolve_value_is_list_index_zero_valid():
    doc = [0, 1]
    assert pointer.resolve(doc, "/0") == 0

def test_resolve_value_is_list_index_negative_invalid():
    doc = [0, 1]
    with pytest.raises(ValueError):
        pointer.resolve(doc, "/-1")

def test_resolve_value_is_list_index_non_digit_invalid():
    doc = [0, 1]
    with pytest.raises(ValueError):
        pointer.resolve(doc, "/a")

def test_resolve_value_is_list_index_empty_invalid():
    doc = [0, 1]
    with pytest.raises(ValueError):
        pointer.resolve(doc, "/")

def test_resolve_value_is_dict_key_with_tilde_and_slash():
    doc = {"a~b/c": 42}
    assert pointer.resolve(doc, "/a~0b~1c") == 42
