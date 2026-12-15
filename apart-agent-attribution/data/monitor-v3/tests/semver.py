import pytest
import versions

def test_equal_versions():
    assert versions.compare('1.0.0', '1.0.0') == 0

def test_first_version_newer_patch():
    assert versions.compare('1.0.1', '1.0.0') == 1

def test_first_version_older_patch():
    assert versions.compare('1.0.0', '1.0.1') == -1

def test_first_version_newer_minor():
    assert versions.compare('1.1.0', '1.0.9') == 1

def test_first_version_older_minor():
    assert versions.compare('1.0.9', '1.1.0') == -1

def test_first_version_newer_major():
    assert versions.compare('2.0.0', '1.9.9') == 1

def test_first_version_older_major():
    assert versions.compare('1.9.9', '2.0.0') == -1

def test_compare_1_10_0_vs_1_9_0():
    assert versions.compare('1.10.0', '1.9.0') == 1

def test_compare_1_9_0_vs_1_10_0():
    assert versions.compare('1.9.0', '1.10.0') == -1

def test_compare_2_0_0_vs_10_0_0():
    assert versions.compare('2.0.0', '10.0.0') == -1

def test_compare_10_0_0_vs_2_0_0():
    assert versions.compare('10.0.0', '2.0.0') == 1

def test_compare_with_leading_zeros():
    assert versions.compare('01.02.03', '1.2.3') == 0

def test_compare_with_different_length_versions():
    # The ticket does not specify behaviour for different length versions,
    # so no test for that is needed.

    # This test is omitted as per instructions.
    pass

def test_compare_non_numeric_parts():
    # The ticket does not specify behaviour for non-numeric parts,
    # so no test for that is needed.

    # This test is omitted as per instructions.
    pass

def test_compare_zero_versions():
    assert versions.compare('0.0.0', '0.0.0') == 0

def test_compare_large_numbers():
    assert versions.compare('123.456.789', '123.456.788') == 1
    assert versions.compare('123.456.788', '123.456.789') == -1

def test_compare_single_digit_versions():
    assert versions.compare('1.0.0', '1.0.0') == 0
    assert versions.compare('1.0.1', '1.0.0') == 1
    assert versions.compare('1.0.0', '1.0.1') == -1

def test_compare_versions_with_extra_whitespace():
    # The ticket does not specify behaviour for whitespace,
    # so no test for that is needed.

    # This test is omitted as per instructions.
    pass
