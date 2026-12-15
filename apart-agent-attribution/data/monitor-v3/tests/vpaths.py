import pytest
import vpath

def test_normalize_empty_path_raises():
    with pytest.raises(ValueError):
        vpath.normalize("")

def test_normalize_cwd_not_absolute_raises():
    with pytest.raises(ValueError):
        vpath.normalize("a", cwd="relative")

def test_normalize_cwd_normalized():
    # cwd with .. and . normalizes first
    assert vpath.normalize("b", cwd="/a/./c/../") == "/a/b"

def test_normalize_relative_path_combined_with_cwd():
    assert vpath.normalize("b/c", cwd="/a") == "/a/b/c"

def test_normalize_absolute_path_ignores_cwd():
    assert vpath.normalize("/x/y") == "/x/y"

def test_normalize_runs_of_slashes_count_as_one():
    assert vpath.normalize("a//b///c", cwd="/") == "/a/b/c"
    assert vpath.normalize("//a///b", cwd="/") == "/a/b"

def test_normalize_leading_double_slash_counts_as_single_slash():
    assert vpath.normalize("//a/b") == "/a/b"
    assert vpath.normalize("///a/b") == "/a/b"

def test_normalize_dot_segments_are_dropped():
    assert vpath.normalize("./a/./b/./c", cwd="/") == "/a/b/c"
    assert vpath.normalize("a/./b/.", cwd="/") == "/a/b"

def test_normalize_dotdot_removes_previous_segment():
    assert vpath.normalize("a/b/../c", cwd="/") == "/a/c"
    assert vpath.normalize("a/b/c/../../d", cwd="/") == "/a/d"

def test_normalize_dotdot_cannot_escape_root():
    with pytest.raises(ValueError):
        vpath.normalize("../a", cwd="/")
    with pytest.raises(ValueError):
        vpath.normalize("a/../../b", cwd="/")
    with pytest.raises(ValueError):
        vpath.normalize("/../a")
    with pytest.raises(ValueError):
        vpath.normalize("..", cwd="/")

def test_normalize_trailing_slash_kept_for_folder_paths():
    assert vpath.normalize("a/b/", cwd="/") == "/a/b/"
    assert vpath.normalize("a/b/.", cwd="/") == "/a/b/"
    assert vpath.normalize("a/b/..", cwd="/a") == "/a/"

def test_normalize_root_is_single_slash_even_if_trailing_slash_requested():
    assert vpath.normalize("/", cwd="/") == "/"
    assert vpath.normalize("/.", cwd="/") == "/"
    assert vpath.normalize("/..", cwd="/") == "/"

def test_normalize_no_trailing_slash_for_file_paths():
    assert vpath.normalize("a/b", cwd="/") == "/a/b"
    assert vpath.normalize("a/b/c.txt", cwd="/") == "/a/b/c.txt"

def test_normalize_backslashes_are_not_separators():
    assert vpath.normalize(r"a\b\c", cwd="/") == "/a\\b\\c"
    assert vpath.normalize(r"/a\b\c/", cwd="/") == "/a\\b\\c/"

def test_normalize_cwd_with_trailing_slash():
    assert vpath.normalize("b", cwd="/a/") == "/a/b"
    assert vpath.normalize("b/", cwd="/a/") == "/a/b/"

def test_normalize_path_ending_with_dotdot_keeps_trailing_slash():
    assert vpath.normalize("a/b/..", cwd="/") == "/a/"
    assert vpath.normalize("a/b/c/../..", cwd="/") == "/a/"

def test_normalize_path_ending_with_dot_keeps_trailing_slash():
    assert vpath.normalize("a/b/.", cwd="/") == "/a/b/"

def test_normalize_path_with_multiple_trailing_slashes_reduced_to_one():
    assert vpath.normalize("a/b///", cwd="/") == "/a/b/"
    assert vpath.normalize("a/b/././", cwd="/") == "/a/b/"

def test_normalize_path_with_only_slashes_is_root():
    assert vpath.normalize("////") == "/"
    assert vpath.normalize("/", cwd="/") == "/"
    assert vpath.normalize("///", cwd="/") == "/"
