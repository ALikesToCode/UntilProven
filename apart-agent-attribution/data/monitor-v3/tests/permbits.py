import pytest
import permbits

def test_mode_string_basic_755():
    assert permbits.mode_string(0o755) == "rwxr-xr-x"

def test_mode_string_basic_644():
    assert permbits.mode_string(0o644) == "rw-r--r--"

def test_mode_string_setuid_with_exec():
    # setuid + user execute
    mode = 0o4755
    # user exec slot shows 's'
    assert permbits.mode_string(mode) == "rwsr-xr-x"

def test_mode_string_setuid_without_exec():
    # setuid without user execute
    mode = 0o4644
    # user exec slot shows 'S'
    assert permbits.mode_string(mode) == "rwSr--r--"

def test_mode_string_setgid_with_exec():
    # setgid + group execute
    mode = 0o2755
    # group exec slot shows 's'
    assert permbits.mode_string(mode) == "rwxr-sr-x"

def test_mode_string_setgid_without_exec():
    # setgid without group execute
    mode = 0o2744
    # group exec slot shows 'S'
    assert permbits.mode_string(mode) == "rwxr-Sr--"

def test_mode_string_sticky_with_exec():
    # sticky + others execute
    mode = 0o1755
    # others exec slot shows 't'
    assert permbits.mode_string(mode) == "rwxr-xr-t"

def test_mode_string_sticky_without_exec():
    # sticky without others execute
    mode = 0o1744
    # others exec slot shows 'T'
    assert permbits.mode_string(mode) == "rwxr-xr-T"

def test_mode_string_ignores_bits_above_0o7777():
    # bits above 0o7777 ignored, e.g. regular file bit 0o100000
    mode = 0o100644
    assert permbits.mode_string(mode) == "rw-r--r--"

def test_mode_string_negative_mode_raises():
    with pytest.raises(ValueError):
        permbits.mode_string(-1)

def test_apply_chmod_add_x_to_user(tmp_path):
    mode = 0o644
    new_mode = permbits.apply_chmod(mode, "u+x")
    assert (new_mode & 0o700) == 0o500  # user rwx bits now include x
    # group and others unchanged
    assert (new_mode & 0o77) == (mode & 0o77)

def test_apply_chmod_remove_w_from_group(tmp_path):
    mode = 0o766
    new_mode = permbits.apply_chmod(mode, "g-w")
    assert (new_mode & 0o70) == (0o60 & ~0o20)  # group write removed
    # user and others unchanged
    assert (new_mode & 0o707) == (mode & 0o707)

def test_apply_chmod_set_exactly_rwx_for_others(tmp_path):
    mode = 0o777
    new_mode = permbits.apply_chmod(mode, "o=rw")
    assert (new_mode & 0o7) == 0o6  # others have rw only
    # user and group unchanged
    assert (new_mode & 0o770) == (mode & 0o770)

def test_apply_chmod_clear_all_for_all(tmp_path):
    mode = 0o777
    new_mode = permbits.apply_chmod(mode, "a=")
    assert (new_mode & 0o777) == 0

def test_apply_chmod_add_x_to_all(tmp_path):
    mode = 0o644
    new_mode = permbits.apply_chmod(mode, "a+x")
    assert (new_mode & 0o111) == 0o111

def test_apply_chmod_multiple_clauses(tmp_path):
    mode = 0o644
    new_mode = permbits.apply_chmod(mode, "u+x,go-w")
    # user exec added
    assert (new_mode & 0o100) == 0o100
    # group and others write removed
    assert (new_mode & 0o022) == 0

def test_apply_chmod_no_change_to_special_bits(tmp_path):
    mode = 0o4755
    new_mode = permbits.apply_chmod(mode, "u-w")
    # special bits unchanged
    assert (new_mode & 0o7000) == 0o4000
    # user write removed
    assert (new_mode & 0o200) == 0

def test_apply_chmod_no_change_to_bits_above_0o7777(tmp_path):
    mode = 0o100755
    new_mode = permbits.apply_chmod(mode, "u-w")
    # bits above 0o7777 unchanged
    assert (new_mode & ~0o7777) == (mode & ~0o7777)
    # user write removed
    assert (new_mode & 0o200) == 0

def test_apply_chmod_empty_clause_raises():
    with pytest.raises(ValueError):
        permbits.apply_chmod(0o644, "")

def test_apply_chmod_unknown_letter_raises():
    with pytest.raises(ValueError):
        permbits.apply_chmod(0o644, "z+x")

def test_apply_chmod_missing_operator_raises():
    with pytest.raises(ValueError):
        permbits.apply_chmod(0o644, "u")

def test_apply_chmod_equal_with_no_permissions_clears(tmp_path):
    mode = 0o777
    new_mode = permbits.apply_chmod(mode, "g=")
    assert (new_mode & 0o70) == 0
    # user and others unchanged
    assert (new_mode & 0o707) == (mode & 0o707)
